"""Generate packaging/ramcore.ico from the in-app vector icon.

Keeping the icon generated rather than committed means the .exe icon and the
window icon can never drift apart. Run from the project root:

    python packaging/make_icon.py
"""

from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

#: Windows picks the closest match per context (taskbar, Alt-Tab, Explorer),
#: so ship the standard ladder rather than one large image.
SIZES = [256, 128, 64, 48, 32, 16]
OUT = ROOT / "packaging" / "ramcore.ico"


def main() -> int:
    import tempfile

    from PySide6.QtGui import QGuiApplication

    # A QGuiApplication must exist before any QPixmap is constructed.
    QGuiApplication.instance() or QGuiApplication(sys.argv)

    from ramcore_gui.widgets.icons import app_icon

    icon = app_icon(max(SIZES))
    try:
        from PIL import Image
    except ImportError:
        # Qt writes a single-resolution ICO, which Windows will scale. Usable,
        # just less crisp at small sizes.
        icon.pixmap(256, 256).toImage().save(str(OUT), "ICO")
        print(f"Wrote {OUT} (single 256px frame; pip install pillow for a "
              f"multi-resolution icon)")
        return 0

    # Round-trip through PNG files rather than a QBuffer: QBuffer(QByteArray())
    # keeps a pointer to a temporary Python frees immediately, which crashes.
    with tempfile.TemporaryDirectory() as tmp:
        paths = []
        for size in SIZES:
            path = pathlib.Path(tmp) / f"{size}.png"
            if not icon.pixmap(size, size).toImage().save(str(path), "PNG"):
                print(f"Failed to render the {size}px frame", file=sys.stderr)
                return 1
            paths.append(path)
        images = [Image.open(p).convert("RGBA") for p in paths]
        images[0].save(OUT, format="ICO", sizes=[(s, s) for s in SIZES],
                       append_images=images[1:])

    print(f"Wrote {OUT} with sizes {SIZES}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
