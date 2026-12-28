"""Make assets/image/TUFU-DB-Tools.icns for macOS from TUFU-DB-Tools.png: python scripts/make-icns.py (works on every system)."""

import os
import struct
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QBuffer, QRect, QRectF, Qt  # noqa: E402
from PySide6.QtGui import QGuiApplication, QImage, QPainter  # noqa: E402

IMAGES = Path(__file__).resolve().parents[1] / "assets" / "image"
KINDS = [(b"icp4", 16), (b"icp5", 32), (b"ic07", 128), (b"ic08", 256), (b"ic09", 512), (b"ic11", 32), (b"ic12", 64), (b"ic13", 256), (b"ic14", 512)]


def visible(image: QImage) -> QRect:
    """The part of the picture that is not transparent."""
    small = image.scaled(image.width() // 4, image.height() // 4)
    points = [(x, y) for y in range(small.height()) for x in range(small.width()) if small.pixelColor(x, y).alpha() > 20]
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return QRect(min(xs) * 4, min(ys) * 4, (max(xs) - min(xs) + 1) * 4, (max(ys) - min(ys) + 1) * 4)


def png(logo: QImage, size: int) -> bytes:
    out = QImage(size, size, QImage.Format_ARGB32_Premultiplied)
    out.fill(Qt.transparent)
    room = size * 0.9                                     # Apple's icons keep a margin
    scale = room / max(logo.width(), logo.height())
    w, h = logo.width() * scale, logo.height() * scale
    # In two steps: a single large reduction looks rough
    small = logo.scaled(max(1, round(w * 2)), max(1, round(h * 2)), Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    p = QPainter(out)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    p.drawImage(QRectF((size - w) / 2, (size - h) / 2, w, h), small)
    p.end()
    buffer = QBuffer()
    buffer.open(QBuffer.WriteOnly)
    out.save(buffer, "PNG")
    return bytes(buffer.data())


def main():
    app = QGuiApplication(sys.argv[:1])  # noqa: F841
    image = QImage(str(IMAGES / "TUFU-DB-Tools.png")).convertToFormat(QImage.Format_ARGB32)
    logo = image.copy(visible(image))
    parts = b"".join(kind + struct.pack(">I", len(data) + 8) + data for kind, data in ((k, png(logo, s)) for k, s in KINDS))
    (IMAGES / "TUFU-DB-Tools.icns").write_bytes(b"icns" + struct.pack(">I", len(parts) + 8) + parts)
    if len(sys.argv) > 1:
        Path(sys.argv[1]).write_bytes(png(logo, 512))


if __name__ == "__main__":
    main()
