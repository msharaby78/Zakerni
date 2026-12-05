"""Programmatic multi-size manuscript icon for system tray and windows."""

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QBrush, QColor, QIcon, QPainter, QPen, QPixmap, QPolygonF


def _render_icon_pixmap(size: int) -> QPixmap:
    pix = QPixmap(size, size)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    pad = size * 0.06
    rect = pix.rect().adjusted(int(pad), int(pad), -int(pad), -int(pad))

    # Deep forest green rounded medallion with antique gold border
    p.setBrush(QBrush(QColor("#1B4D3E")))
    pen_w = max(1.5, size * 0.06)
    p.setPen(QPen(QColor("#D4AE57"), pen_w))
    p.drawRoundedRect(rect, size * 0.22, size * 0.22)

    # Geometric 8-point Rub-el-Hizb inspired star in warm gold
    cx = size / 2.0
    cy = size / 2.0
    r = size * 0.27
    sq1 = QPolygonF([
        QPointF(cx - r, cy - r),
        QPointF(cx + r, cy - r),
        QPointF(cx + r, cy + r),
        QPointF(cx - r, cy + r),
    ])
    d = r * 1.4142
    sq2 = QPolygonF([
        QPointF(cx, cy - d),
        QPointF(cx + d, cy),
        QPointF(cx, cy + d),
        QPointF(cx - d, cy),
    ])
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor("#EFE9DC"), max(1.2, size * 0.055)))
    p.drawPolygon(sq1)
    p.drawPolygon(sq2)

    # Center dot
    p.setBrush(QBrush(QColor("#D4AE57")))
    p.setPen(Qt.PenStyle.NoPen)
    dot_r = max(1.5, size * 0.07)
    p.drawEllipse(QPointF(cx, cy), dot_r, dot_r)
    p.end()
    return pix


def create_app_icon() -> QIcon:
    """Create a multi-DPI crisp QIcon for tray and windows."""
    icon = QIcon()
    for sz in (16, 24, 32, 48, 64):
        icon.addPixmap(_render_icon_pixmap(sz))
    return icon
