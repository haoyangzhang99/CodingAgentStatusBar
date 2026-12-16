"""Draw the Coding Agent Status Bar app icon and write AppIcon.png and AppIcon.icns.

The icon is a menu bar capsule in black and white, like the macOS menu bar. It
holds three statuses: working (a progress ring), done (a checkmark) and needs
you (the large solid light). Every size is drawn directly; 32 and 16 px have
their own simpler art, aligned to whole pixels.

Run on macOS from the project folder:  uv run python assets/make_icon.py
"""

import subprocess
import tempfile
from pathlib import Path

import AppKit

SIZE = 1024  # drawing units; every size shares this grid, with y pointing down
MID = SIZE / 2
OUT = Path(__file__).resolve().parent

# Pixel art: "#" black, "+" half black, "-" light gray, "o" white.
RING_32 = ("+##-", "#..-", "#..#", "+##+")
CHECK_32 = ("....#", "+..##", "##.#.", ".##..")
BANG_32 = ("oo", "oo", "oo", "oo", "..", "oo")
CAPSULE_16 = ("+####", "#....", "#.#.#", "#.#.#", "#....", "+####")
LIGHT_16 = ("-####-", "+#oo#+", "##oo##", "##oo##", "##oo##", "######", "+#oo#+", "-####-")


def gray(level: int, alpha: float = 1.0):
    # Device colors are written to the bitmap unconverted; the file is tagged sRGB below.
    v = level / 255
    return AppKit.NSColor.colorWithDeviceRed_green_blue_alpha_(v, v, v, alpha)


BLACK, WHITE = gray(16), gray(255)
INK = {"#": BLACK, "+": gray(16, 0.5), "-": gray(16, 0.22), "o": WHITE}


def rounded(x, y, w, h, radius):
    return AppKit.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
        ((x, y), (w, h)), radius, radius
    )


def circle(x, y, r):
    return AppKit.NSBezierPath.bezierPathWithOvalInRect_(((x - r, y - r), (2 * r, 2 * r)))


def fill(path, color):
    color.setFill()
    path.fill()


def stroke(path, width, color):
    path.setLineWidth_(width)
    color.setStroke()
    path.stroke()


def pixels(rows, x, y, unit):
    """Paint pixel art with its top-left corner at pixel (x, y)."""
    for dy, row in enumerate(rows):
        for dx, char in enumerate(row):
            if char in INK:
                box = (((x + dx) * unit, (y + dy) * unit), (unit, unit))
                fill(AppKit.NSBezierPath.bezierPathWithRect_(box), INK[char])


def tile_shape():
    """The standard 824 x 824 macOS tile, with continuous corners."""
    near, far, corner, handle = 100, 924, 225, 70
    path = AppKit.NSBezierPath.bezierPath()
    path.moveToPoint_((near + corner, near))
    # Each corner: where its curve starts, its two control points, and where it ends.
    for start, c1, c2, end in (
        ((far - corner, near), (far - handle, near), (far, near + handle), (far, near + corner)),
        ((far, far - corner), (far, far - handle), (far - handle, far), (far - corner, far)),
        ((near + corner, far), (near + handle, far), (near, far - handle), (near, far - corner)),
        ((near, near + corner), (near, near + handle), (near + handle, near), (near + corner, near)),
    ):
        path.lineToPoint_(start)
        path.curveToPoint_controlPoint1_controlPoint2_(end, c1, c2)
    path.closePath()
    return path


def draw_tile(shape, px):
    """A white tile with soft gray shading and a shadow."""
    scale = px / SIZE  # shadows ignore the drawing transform
    AppKit.NSGraphicsContext.saveGraphicsState()
    shadow = AppKit.NSShadow.alloc().init()
    shadow.setShadowOffset_((0, -10 * scale))
    shadow.setShadowBlurRadius_(24 * scale)
    shadow.setShadowColor_(gray(0, 0.35))
    shadow.set()
    fill(shape, WHITE)
    AppKit.NSGraphicsContext.restoreGraphicsState()

    gradient = AppKit.NSGradient.alloc().initWithStartingColor_endingColor_(gray(255), gray(228))
    gradient.drawInBezierPath_angle_(shape, 90)

    AppKit.NSGraphicsContext.saveGraphicsState()
    shape.addClip()
    # Only the inner half shows; keep it at least one pixel wide.
    stroke(shape, max(8, 2 * SIZE / px), gray(0, 0.14))
    AppKit.NSGraphicsContext.restoreGraphicsState()


def draw_capsule(x, y, w, h, line, light, gap):
    """The outlined capsule, cut back by `gap` around the solid light (x, y, r) it runs into."""
    cx, cy, r = light
    AppKit.NSGraphicsContext.saveGraphicsState()
    clip = AppKit.NSBezierPath.bezierPathWithRect_(((0, 0), (SIZE, SIZE)))
    clip.appendBezierPath_(circle(cx, cy, r + gap))
    clip.setWindingRule_(AppKit.NSWindingRuleEvenOdd)
    clip.addClip()
    inset = line / 2
    outline = rounded(x + inset, y + inset, w - line, h - line, (h - line) / 2)
    stroke(outline, line, BLACK)
    AppKit.NSGraphicsContext.restoreGraphicsState()
    fill(circle(cx, cy, r), BLACK)


def draw_large(px):
    draw_tile(tile_shape(), px)
    draw_capsule(136, 370, 648, 284, 28, light=(724, MID, 164), gap=24)

    # Working: a progress ring, three quarters black.
    stroke(circle(268, MID, 52), 32, gray(205))
    ring = AppKit.NSBezierPath.bezierPath()
    ring.appendBezierPathWithArcWithCenter_radius_startAngle_endAngle_((268, MID), 52, 0, 270)
    stroke(ring, 32, BLACK)

    # Done: a checkmark.
    check = AppKit.NSBezierPath.bezierPath()
    check.moveToPoint_((382, 514))
    check.lineToPoint_((424, 556))
    check.lineToPoint_((498, 468))
    check.setLineCapStyle_(AppKit.NSLineCapStyleRound)
    check.setLineJoinStyle_(AppKit.NSLineJoinStyleRound)
    stroke(check, 36, BLACK)

    # Needs you: an exclamation mark on the solid light.
    fill(rounded(699, 409, 50, 130, 25), WHITE)
    fill(circle(724, 592, 30), WHITE)


def draw_32(px):
    unit = SIZE / px
    draw_tile(rounded(3 * unit, 3 * unit, 26 * unit, 26 * unit, 6 * unit), px)
    light = (23 * unit, 16 * unit, 5 * unit)
    draw_capsule(4 * unit, 11 * unit, 19 * unit, 10 * unit, unit, light, gap=unit)
    pixels(RING_32, 6, 14, unit)
    pixels(CHECK_32, 11, 14, unit)
    pixels(BANG_32, 22, 13, unit)


def draw_16(px):
    unit = SIZE / px
    draw_tile(rounded(unit, unit, 14 * unit, 14 * unit, 3.2 * unit), px)
    pixels(CAPSULE_16, 2, 5, unit)
    pixels(LIGHT_16, 8, 4, unit)


def render(px: int) -> bytes:
    """The icon as PNG data, px x px."""
    rep = AppKit.NSBitmapImageRep.alloc().initWithBitmapDataPlanes_pixelsWide_pixelsHigh_bitsPerSample_samplesPerPixel_hasAlpha_isPlanar_colorSpaceName_bytesPerRow_bitsPerPixel_(
        None, px, px, 8, 4, True, False, AppKit.NSDeviceRGBColorSpace, 0, 0
    )
    context = AppKit.NSGraphicsContext.graphicsContextWithBitmapImageRep_(rep)
    AppKit.NSGraphicsContext.saveGraphicsState()
    AppKit.NSGraphicsContext.setCurrentContext_(context)
    # Map the top-left-origin drawing units onto the bitmap (AppKit's origin is bottom-left).
    transform = AppKit.NSAffineTransform.transform()
    transform.translateXBy_yBy_(0, px)
    transform.scaleXBy_yBy_(px / SIZE, -px / SIZE)
    transform.concat()
    {16: draw_16, 32: draw_32}.get(px, draw_large)(px)
    context.flushGraphics()
    AppKit.NSGraphicsContext.restoreGraphicsState()
    rep = rep.bitmapImageRepByRetaggingWithColorSpace_(AppKit.NSColorSpace.sRGBColorSpace())
    return bytes(rep.representationUsingType_properties_(AppKit.NSBitmapImageFileTypePNG, None))


def main():
    master = OUT / "AppIcon.png"
    master.write_bytes(render(SIZE))

    with tempfile.TemporaryDirectory() as tmp:
        iconset = Path(tmp) / "AppIcon.iconset"
        iconset.mkdir()
        for points in (16, 32, 128, 256, 512):
            for scale in (1, 2):
                name = f"icon_{points}x{points}{'@2x' if scale == 2 else ''}.png"
                (iconset / name).write_bytes(render(points * scale))
        subprocess.run(
            ["iconutil", "-c", "icns", str(iconset), "-o", str(OUT / "AppIcon.icns")],
            check=True,
        )
    print(f"Wrote {master} and {OUT / 'AppIcon.icns'}")


if __name__ == "__main__":
    main()
