"""macOS notifications, for the app that install.sh builds."""

from typing import Any, Callable

from ..core.apps import own_app_path
from ..core.events import Event
from ..utils.logger import error

# Whether macOS lets the app notify you.
UNAVAILABLE = "unavailable"  # Not running as the built app, which macOS requires
NOT_ASKED = "not asked"
ALLOWED = "allowed"
DENIED = "denied"

# UNAuthorizationStatusNotDetermined and UNAuthorizationStatusDenied; the others allow it.
STATUSES = {0: NOT_ASKED, 1: DENIED}
# UNAuthorizationOptionAlert
ALERT = 1 << 2
# UNNotificationPresentationOptionList and Banner
LIST_AND_BANNER = 1 << 3 | 1 << 4

DELEGATE_CLASS = "CodingAgentStatusBarNotificationDelegate"


def _block(*arguments: bytes) -> dict:
    """The signature of a callback block that returns nothing."""
    return {"callable": {
        "retval": {"type": b"v"},
        "arguments": {0: {"type": b"^v"}, **{
            index: {"type": kind} for index, kind in enumerate(arguments, 1)
        }},
    }}


def load_framework() -> dict:
    """Load UserNotifications. PyObjC's package for it isn't a dependency, so this describes the
    blocks its methods take."""
    import objc

    found: dict = {}
    objc.loadBundle(
        "UserNotifications", found,
        bundle_path="/System/Library/Frameworks/UserNotifications.framework",
    )
    for owner, selector, position, block in (
        (b"UNUserNotificationCenter", b"requestAuthorizationWithOptions:completionHandler:",
         3, _block(b"Z", b"@")),
        (b"UNUserNotificationCenter", b"getNotificationSettingsWithCompletionHandler:",
         2, _block(b"@")),
        (b"UNUserNotificationCenter", b"addNotificationRequest:withCompletionHandler:",
         3, _block(b"@")),
        (b"NSObject",
         b"userNotificationCenter:willPresentNotification:withCompletionHandler:",
         4, _block(b"Q")),
        (b"NSObject",
         b"userNotificationCenter:didReceiveNotificationResponse:withCompletionHandler:",
         4, _block()),
    ):
        objc.registerMetaDataForSelector(owner, selector, {"arguments": {position: block}})
    return found


def clicked(on_click: Callable[[str], None], event_id: str) -> None:
    """Handle a click on the main thread. An error here must not stop the app."""
    try:
        on_click(event_id)
    except Exception as exc:
        error(f"Could not handle a notification click: {exc}")


def delegate_class() -> Any:
    """An Objective-C class that hears about notifications. As with the Settings window's, a
    reloaded module reuses the first one."""
    import AppKit
    import objc
    from PyObjCTools import AppHelper

    try:
        return objc.lookUpClass(DELEGATE_CLASS)
    except objc.nosuchclass_error:
        pass

    class CodingAgentStatusBarNotificationDelegate(AppKit.NSObject):
        def userNotificationCenter_willPresentNotification_withCompletionHandler_(
            self, center, notification, done
        ):
            # Otherwise macOS hides it while the Settings window is in front.
            done(LIST_AND_BANNER)

        def userNotificationCenter_didReceiveNotificationResponse_withCompletionHandler_(
            self, center, response, done
        ):
            try:
                event_id = str(response.notification().request().identifier())
                # macOS may call this on another thread. The click opens apps and can show an
                # alert, which only the main thread may do, so it runs there after this returns.
                AppHelper.callAfter(clicked, self.on_click, event_id)
            finally:
                done()

    return CodingAgentStatusBarNotificationDelegate


class Notifier:
    """Sends notifications and knows whether macOS allows them."""

    def __init__(self, on_click: Callable[[str], None]):
        """`on_click` gets the ID of the event whose notification was clicked."""
        self.permission = UNAVAILABLE
        self._center: Any = None
        # macOS stops a process that asks for this without being an app.
        if own_app_path() is None:
            return
        try:
            self._framework = load_framework()
            self._center = self._framework["UNUserNotificationCenter"].currentNotificationCenter()
            self._delegate = delegate_class().alloc().init()
            self._delegate.on_click = on_click
            self._center.setDelegate_(self._delegate)
            self.permission = NOT_ASKED
            self.check()
        except Exception as exc:
            self._center = None
            error(f"Notifications are unavailable: {exc}")

    def check(self) -> None:
        """Update `permission`, which can change in System Settings at any time."""
        if self._center is None:
            return

        def received(settings: Any) -> None:
            self.permission = STATUSES.get(settings.authorizationStatus(), ALLOWED)

        self._center.getNotificationSettingsWithCompletionHandler_(received)

    def ask(self) -> None:
        """Ask for permission. macOS shows its question only once; later it just answers."""
        if self._center is not None:
            self._center.requestAuthorizationWithOptions_completionHandler_(
                ALERT, lambda allowed, problem: self.check()
            )

    def send(self, event: Event) -> None:
        if self._center is None:
            return
        content = self._framework["UNMutableNotificationContent"].alloc().init()
        content.setTitle_(event.app.name)
        content.setBody_(event.text)
        request = self._framework["UNNotificationRequest"]
        self._center.addNotificationRequest_withCompletionHandler_(
            request.requestWithIdentifier_content_trigger_(event.id, content, None), self._sent
        )

    def _sent(self, problem: Any) -> None:
        if problem is not None and self.permission != DENIED:
            error(f"Could not send a notification: {problem.localizedDescription()}")
