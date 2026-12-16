"""Finds what to notify you about: a session that starts waiting for you, or finishes."""

from dataclasses import dataclass
from typing import Iterable

from .apps import App
from .models import Agent, SessionStatus

ATTENTION, DONE = "attention", "done"
# Sessions to remember, so a long-running app doesn't collect them forever.
MAX_SESSIONS = 1_000


@dataclass(frozen=True)
class Event:
    app: App
    agent: Agent
    kind: str

    @property
    def id(self) -> str:
        """One notification per session: a new one replaces the one before."""
        return f"{self.app.key}:{self.agent.id}"

    @property
    def time(self) -> float:
        """When it happened; 0 if unknown."""
        return self.agent.finished if self.kind == DONE else self.agent.asked

    @property
    def text(self) -> str:
        """Says only what happened and in which project folder."""
        if self.kind == DONE:
            what = "Done"
        elif not self.agent.has_pending_ask_user:
            what = "Waiting for your approval"
        elif not self.agent.needs_approval:
            what = "Waiting for your answer"
        else:
            what = "Needs your attention"
        return f"{what} in {self.agent.dir}" if self.agent.dir else what


@dataclass(frozen=True)
class Seen:
    asked: float = 0
    finished: float = 0
    waiting: bool = False
    busy: bool = False


class EventTracker:
    """Compares each reading with the one before. Every request and every finished turn carries the
    time it happened, so one that drops out of a reading and comes back isn't reported again."""

    def __init__(self) -> None:
        self._seen: dict[tuple[str, str], Seen] = {}
        self._started = False

    def update(self, sessions: Iterable[tuple[App, Agent]]) -> list[Event]:
        events = []
        for app, agent in sessions:
            key = (app.key, agent.id)
            # Removed and added again, so the sessions at the start are the ones gone longest.
            before = self._seen.pop(key, Seen())
            waiting = agent.needs_approval or agent.has_pending_ask_user
            busy = agent.status == SessionStatus.BUSY
            finished = not busy and not waiting and not agent.is_subagent
            # An OpenCode plugin loaded before an update doesn't send the times yet.
            if waiting and (agent.asked != before.asked if agent.asked else not before.waiting):
                events.append(Event(app, agent, ATTENTION))
            elif finished and (
                agent.finished != before.finished if agent.finished else before.busy
            ):
                events.append(Event(app, agent, DONE))
            self._seen[key] = Seen(
                asked=agent.asked if waiting and agent.asked else before.asked,
                finished=agent.finished if finished and agent.finished else before.finished,
                waiting=waiting, busy=busy,
            )
        while len(self._seen) > MAX_SESSIONS:
            del self._seen[next(iter(self._seen))]
        if not self._started:
            # What was already going on when the app started may have been reported before.
            self._started = True
            return []
        return events
