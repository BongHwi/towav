from __future__ import annotations

import math
import shutil
import subprocess
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage, QLinearGradient, QPainter, QPainterPath, QPen


ROOT = Path(__file__).resolve().parents[1]
ICONSET = ROOT / "ToWav.app" / "Contents" / "Resources" / "ToWav.iconset"
ICNS = ROOT / "ToWav.app" / "Contents" / "Resources" / "ToWav.icns"


SIZES = {
    "icon_16x16.png": 16,
    "icon_16x16@2x.png": 32,
    "icon_32x32.png": 32,
    "icon_32x32@2x.png": 64,
    "icon_128x128.png": 128,
    "icon_128x128@2x.png": 256,
    "icon_256x256.png": 256,
    "icon_256x256@2x.png": 512,
    "icon_512x512.png": 512,
    "icon_512x512@2x.png": 1024,
}


def draw_icon(size: int, path: Path) -> None:
    image = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)

    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)

    pad = size * 0.07
    body = QRectF(pad, pad, size - pad * 2, size - pad * 2)
    radius = size * 0.20

    bg = QLinearGradient(body.topLeft(), body.bottomRight())
    bg.setColorAt(0.0, QColor("#26313f"))
    bg.setColorAt(0.55, QColor("#11151c"))
    bg.setColorAt(1.0, QColor("#07090d"))

    painter.setBrush(bg)
    painter.setPen(QPen(QColor(255, 255, 255, 40), max(1.0, size * 0.012)))
    painter.drawRoundedRect(body, radius, radius)

    wave_rect = body.adjusted(size * 0.13, size * 0.22, -size * 0.13, -size * 0.23)
    mid_y = wave_rect.center().y()

    glow_pen = QPen(QColor(89, 195, 255, 80), max(2.0, size * 0.045))
    glow_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(glow_pen)
    painter.drawPath(wave_path(wave_rect, mid_y, size))

    wave_pen = QPen(QColor("#59c3ff"), max(1.4, size * 0.020))
    wave_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    wave_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(wave_pen)
    painter.drawPath(wave_path(wave_rect, mid_y, size))

    handle_pen = QPen(QColor("#ffd166"), max(2.0, size * 0.032))
    handle_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(handle_pen)
    left_x = wave_rect.left() + wave_rect.width() * 0.16
    right_x = wave_rect.right() - wave_rect.width() * 0.16
    painter.drawLine(QPointF(left_x, wave_rect.top()), QPointF(left_x, wave_rect.bottom()))
    painter.drawLine(QPointF(right_x, wave_rect.top()), QPointF(right_x, wave_rect.bottom()))

    playhead_pen = QPen(QColor("#ffffff"), max(1.2, size * 0.018))
    playhead_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(playhead_pen)
    painter.drawLine(QPointF(wave_rect.center().x(), wave_rect.top() + size * 0.04), QPointF(wave_rect.center().x(), wave_rect.bottom() - size * 0.04))

    painter.end()
    image.save(str(path))


def wave_path(rect: QRectF, mid_y: float, size: int) -> QPainterPath:
    path = QPainterPath()
    samples = 36
    for i in range(samples):
        x = rect.left() + rect.width() * i / (samples - 1)
        envelope = math.sin(math.pi * i / (samples - 1)) ** 0.35
        amp = rect.height() * 0.37 * envelope
        y = mid_y + math.sin(i * 1.45) * amp
        if i == 0:
            path.moveTo(x, y)
        else:
            path.lineTo(x, y)
    return path


def main() -> int:
    app = QGuiApplication([])
    del app
    if ICONSET.exists():
        shutil.rmtree(ICONSET)
    ICONSET.mkdir(parents=True)
    for name, size in SIZES.items():
        draw_icon(size, ICONSET / name)
    subprocess.run(["iconutil", "-c", "icns", str(ICONSET), "-o", str(ICNS)], check=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
