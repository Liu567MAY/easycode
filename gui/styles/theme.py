"""从 GUI 自有的样式目录加载 Qt 样式表和线性图标。"""

import re
from html import escape
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QBitmap, QColor, QFont, QIcon, QImage, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication

RESOURCES = Path(__file__).parent
ASSETS = RESOURCES / "assets"
STATUS_COLORS = {"已完成": "#218840", "已恢复": "#218840", "失败": "#cd1d30", "就绪": "#93989e"}
PROJECT_COLOR = "#171923"
ICON_COLORS = {
    "new_chat": "#df070d", "clock": "#df070d", "edit": "#d8243c", "arrow": "white", "stop": "white",
}
PATHS = {
    "new_chat": "M12 4H5a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2h13a2 2 0 0 0 2-2v-7 M10 11l9-9 3 3-9 9-4 1z",
    "clock": "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0 M12 6v6l4 2",
    "chat": "M6 4h12a3 3 0 0 1 3 3v8a3 3 0 0 1-3 3h-7l-4 3v-3H6a3 3 0 0 1-3-3V7a3 3 0 0 1 3-3z",
    "activity": "M2 12h5l3-8 4 16 3-8h5",
    "panel": "M5 4h14a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2z M14 4v16",
    "spark": "M10 4c0 6-2 8-8 8 6 0 8 2 8 8 0-6 2-8 8-8-6 0-8-2-8-8z M19 2v6 M16 5h6",
    "plus": "M12 4v16 M4 12h16",
    "more": "M4 11a1 1 0 1 1 0 2a1 1 0 1 1 0-2 M12 11a1 1 0 1 1 0 2a1 1 0 1 1 0-2 M20 11a1 1 0 1 1 0 2a1 1 0 1 1 0-2",
    "trash": "M3 6h18 M6 6l1 14h10l1-14 M9 6V3h6v3 M10 10v6 M14 10v6",
    "arrow": "M3 3l18 9-18 9 3-9z M6 12h14",
    "stop": "M6 6h12v12H6z",
    "search": "M18.5 10a8.5 8.5 0 1 1-17 0 8.5 8.5 0 1 1 17 0 M16 16l6.5 6.5",
    "folder": "M3 7a2 2 0 0 1 2-2h5l2 2h7a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z",
    "lock": "M5 10h14v10H5z M8 10V7a4 4 0 1 1 8 0v3 M12 14v2",
    "edit": "M4 16L16 4a2 2 0 0 1 3 0l1 1a2 2 0 0 1 0 3L8 20H4z M14 6l4 4",
    "check": "M4 12l5 5L20 6",
    "x": "M6 6l12 12M18 6L6 18",
    "down": "M6 9l6 6 6-6",
    "right": "M9 6l6 6-6 6",
    "minus": "M5 12h14",
    "keyboard": "M3 5h18v14H3zM6 9h.1M10 9h.1M14 9h.1M18 9h.1M7 12h.1M12 12h.1M17 12h.1M9 15h6",
}


def icon(name: str, color: str | None = None) -> QIcon:
    """按名称和描边颜色绘制矢量路径，返回适合高分屏的 Qt 图标。"""
    color = color or ICON_COLORS.get(name, PROJECT_COLOR)
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24">'
        f'<path fill="none" stroke="{color}" stroke-width="1.7" stroke-linejoin="round" '
        f'stroke-linecap="round" d="{PATHS[name]}"/></svg>'
    )
    pixmap = QPixmap(48, 48)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    QSvgRenderer(svg.encode()).render(painter)
    painter.end()
    return QIcon(pixmap)


def project_logo() -> QIcon:
    """从雪人原图生成有深色轮廓的窗口和欢迎页图标，无参数，返回 Qt 图标。"""
    image = QImage(str(ASSETS / "snowman.png")).copy(392, 278, 526, 682)
    # 原图深色背景有细微色差，用低色深副本识别边缘，保留原始像素颜色。
    mask = image.convertToFormat(QImage.Format.Format_RGB444).createHeuristicMask()
    cutout = QBitmap.fromImage(mask)
    snowman = QPixmap.fromImage(image)
    snowman.setMask(cutout)
    # 在原分辨率上沿八个方向铺底，缩放后杯盖、皇冠和白色杯身仍有清晰的边界。
    edge = QPixmap(image.size())
    edge.fill(QColor("#2b242a"))
    edge.setMask(cutout)
    logo = QPixmap(image.size())
    logo.fill(Qt.GlobalColor.transparent)
    painter = QPainter(logo)
    for x, y in ((0, 10), (0, -10), (10, 0), (-10, 0), (7, 7), (7, -7), (-7, 7), (-7, -7)):
        painter.drawPixmap(x, y, edge)
    painter.drawPixmap(0, 0, snowman)
    painter.end()
    return QIcon(logo)


def toolbox_cover(size: int, ratio: float) -> QPixmap:
    """按逻辑边长和设备倍率返回透明背景的工具箱图标。"""
    source = QImage(str(ASSETS / "toolbox.png"))
    margin = source.width() // 7
    image = source.copy(source.rect().adjusted(margin, margin, -margin, -margin))
    # 从外缘识别底色，保留雪人白色的脸。提手内孔与外缘不连通，单独清空。
    mask = QBitmap.fromImage(image.convertToFormat(QImage.Format.Format_RGB444).createHeuristicMask())
    with QPainter(mask) as painter:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(Qt.GlobalColor.color0)
        painter.drawRoundedRect(357, 116, 180, 49, 18, 18)
    cover = QPixmap.fromImage(image)
    cover.setMask(mask)
    cover = cover.scaledToWidth(round(size * ratio), Qt.TransformationMode.SmoothTransformation)
    cover.setDevicePixelRatio(ratio)
    return cover


def apply_style(app: QApplication) -> None:
    """为传入的桌面应用加载图标和 QSS，资源路径独立于工作区，无返回值。"""
    # 中英文分别使用本机字体，避免高分屏上的细笔画出现彩色边缘。
    font = QFont(["Segoe UI Variable", "Segoe UI", "PingFang SC", "Noto Sans SC", "Microsoft YaHei UI"])
    font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias | QFont.StyleStrategy.NoSubpixelAntialias)
    app.setFont(font)
    app.setWindowIcon(project_logo())
    style = (RESOURCES / "easycode.qss").read_text(encoding="utf-8")
    app.setStyleSheet(style)


def status_text(text: str) -> str:
    """按状态文字返回带颜色标识的安全富文本。"""
    color = STATUS_COLORS.get(text, "#c58123")
    return f'<span style="color:{color}">●</span> &nbsp; {escape(text)}'


def tool_icon(success: bool, *, chat: bool = False) -> QIcon:
    """按执行结果和显示区域返回对应的工具图标。"""
    if success:
        return icon("check", "#13854c" if chat else "#14805e")
    return icon("x", "#cf1930" if chat else "#d6213c")


def highlighted_code(code: str) -> str:
    """转义代码原文并为关键字着色，返回用于代码块的富文本。"""
    keywords = r"\b(await|async|def|return|import|from|class|for|if|else|while|try|except|with)\b"
    safe = re.sub(keywords, r'<span style="color:#ce1833">\1</span>', escape(code))
    return f'<pre style="margin:0; font-family:Consolas">{safe}</pre>'
