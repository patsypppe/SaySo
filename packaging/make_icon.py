"""Draws the SaySo mark: the app icon and the menu bar icon (macOS only).

The mark is five bars of a voice level that together read as an S.
Run after changing it:  uv run python packaging/make_icon.py
"""

import subprocess
import tempfile
from pathlib import Path

import AppKit
import Foundation

ROOT = Path(__file__).resolve().parent.parent
ICNS = ROOT / "packaging" / "SaySo.icns"
MENUBAR = ROOT / "src" / "sayso" / "ui" / "assets" / "menubar.png"

# Left and right edge of each bar, top to bottom, as parts of the mark's width.
# Turning the mark half way round gives the same shape, as with a letter S.
BARS = ((0.22, 0.92), (0.08, 0.40), (0.17, 0.83), (0.60, 0.92), (0.08, 0.78))
BAR = 0.155
GAP = (1.0 - BAR * len(BARS)) / (len(BARS) - 1)

MINT = (0.43, 0.91, 0.85)
AMBER = (1.0, 0.77, 0.42)
NIGHT_TOP = (0.17, 0.21, 0.37)
NIGHT_BOTTOM = (0.05, 0.06, 0.12)

CANVAS = 1024
BODY = 824  # Apple's icon grid leaves a margin around the tile
RADIUS = 186
MARK = 500


def colour(rgb: tuple[float, float, float], alpha: float = 1.0) -> AppKit.NSColor:
    return AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(*rgb, alpha)


def rounded(x: float, y: float, w: float, h: float, r: float) -> AppKit.NSBezierPath:
    rect = Foundation.NSMakeRect(x, y, w, h)
    return AppKit.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(rect, r, r)


def mark(left: float, bottom: float, size: float) -> AppKit.NSBezierPath:
    path = AppKit.NSBezierPath.bezierPath()
    height = BAR * size
    for index, (start, end) in enumerate(BARS):
        y = bottom + size - height - index * (BAR + GAP) * size
        bar = rounded(left + start * size, y, (end - start) * size, height, height / 2)
        path.appendBezierPath_(bar)
    return path


def shade(top: AppKit.NSColor, bottom: AppKit.NSColor) -> AppKit.NSGradient:
    return AppKit.NSGradient.alloc().initWithStartingColor_endingColor_(bottom, top)


def draw_tile() -> None:
    edge = (CANVAS - BODY) / 2
    tile = rounded(edge, edge, BODY, BODY, RADIUS)

    AppKit.NSGraphicsContext.saveGraphicsState()
    shadow = AppKit.NSShadow.alloc().init()
    shadow.setShadowOffset_(Foundation.NSMakeSize(0, -12))
    shadow.setShadowBlurRadius_(28)
    shadow.setShadowColor_(colour((0, 0, 0), 0.35))
    shadow.set()
    colour(NIGHT_BOTTOM).set()
    tile.fill()
    AppKit.NSGraphicsContext.restoreGraphicsState()

    shade(colour(NIGHT_TOP), colour(NIGHT_BOTTOM)).drawInBezierPath_angle_(tile, 90)

    # Light falling on the top half of the glass.
    AppKit.NSGraphicsContext.saveGraphicsState()
    tile.addClip()
    sheen = rounded(edge - 120, CANVAS * 0.56, BODY + 240, BODY * 0.7, BODY * 0.35)
    shade(colour((1, 1, 1), 0.13), colour((1, 1, 1), 0.0)).drawInBezierPath_angle_(sheen, 90)
    AppKit.NSGraphicsContext.restoreGraphicsState()

    rim = rounded(edge + 3, edge + 3, BODY - 6, BODY - 6, RADIUS - 3)
    rim.setLineWidth_(6)
    colour((1, 1, 1), 0.14).set()
    rim.stroke()

    start = (CANVAS - MARK) / 2
    shape = mark(start, start, MARK)
    AppKit.NSGraphicsContext.saveGraphicsState()
    glow = AppKit.NSShadow.alloc().init()
    glow.setShadowOffset_(Foundation.NSMakeSize(0, 0))
    glow.setShadowBlurRadius_(46)
    glow.setShadowColor_(colour(MINT, 0.55))
    glow.set()
    colour(MINT).set()
    shape.fill()
    AppKit.NSGraphicsContext.restoreGraphicsState()
    # One gradient over the whole mark, not one per bar.
    AppKit.NSGraphicsContext.saveGraphicsState()
    shape.addClip()
    box = Foundation.NSMakeRect(start, start, MARK, MARK)
    shade(colour(MINT), colour(AMBER)).drawInRect_angle_(box, 90)
    AppKit.NSGraphicsContext.restoreGraphicsState()


def write_png(path: Path, pixels: int, draw, design: int) -> None:
    rep = AppKit.NSBitmapImageRep.alloc().initWithBitmapDataPlanes_pixelsWide_pixelsHigh_bitsPerSample_samplesPerPixel_hasAlpha_isPlanar_colorSpaceName_bytesPerRow_bitsPerPixel_(  # noqa: E501
        None, pixels, pixels, 8, 4, True, False, AppKit.NSCalibratedRGBColorSpace, 0, 0
    )
    AppKit.NSGraphicsContext.saveGraphicsState()
    AppKit.NSGraphicsContext.setCurrentContext_(
        AppKit.NSGraphicsContext.graphicsContextWithBitmapImageRep_(rep)
    )
    scale = AppKit.NSAffineTransform.transform()
    scale.scaleBy_(pixels / design)
    scale.concat()
    draw()
    AppKit.NSGraphicsContext.restoreGraphicsState()
    data = rep.representationUsingType_properties_(AppKit.NSBitmapImageFileTypePNG, {})
    path.parent.mkdir(parents=True, exist_ok=True)
    data.writeToFile_atomically_(str(path), True)


def draw_menubar() -> None:
    AppKit.NSColor.blackColor().set()  # a template image: macOS picks the colour
    mark(4, 4, 32).fill()


def main() -> None:
    with tempfile.TemporaryDirectory() as folder:
        iconset = Path(folder) / "SaySo.iconset"
        for points in (16, 32, 128, 256, 512):
            write_png(iconset / f"icon_{points}x{points}.png", points, draw_tile, CANVAS)
            write_png(iconset / f"icon_{points}x{points}@2x.png", points * 2, draw_tile, CANVAS)
        subprocess.run(["iconutil", "-c", "icns", str(iconset), "-o", str(ICNS)], check=True)
    write_png(MENUBAR, 40, draw_menubar, 40)
    print(f"wrote {ICNS.name} and {MENUBAR.name}")


if __name__ == "__main__":
    main()
