"""Generate assets/zakerni.ico using the app's programmatic Qt icon renderer."""

import sys
from pathlib import Path
from PIL import Image
from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtWidgets import QApplication
import io

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from zakerni.icon import _render_icon_pixmap  # noqa: E402


def main() -> None:
    _app = QApplication.instance() or QApplication(sys.argv)
    out = Path(__file__).resolve().parents[1] / "assets" / "zakerni.ico"
    out.parent.mkdir(parents=True, exist_ok=True)

    images = []
    for sz in (16, 24, 32, 48, 64, 128, 256):
        pix = _render_icon_pixmap(sz)
        buf = QBuffer()
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        pix.save(buf, "PNG")
        images.append(Image.open(io.BytesIO(bytes(buf.data()))).convert("RGBA"))

    images[-1].save(
        out,
        format="ICO",
        sizes=[(im.width, im.height) for im in images],
        append_images=images[:-1],
    )
    print(f"Generated {out} ({out.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
