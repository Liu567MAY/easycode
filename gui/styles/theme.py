"""从 GUI 自有的样式目录加载 Qt 样式表和线性图标。"""

import re
from html import escape
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QBitmap, QColor, QIcon, QImage, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication

RESOURCES = Path(__file__).parent
ASSETS = RESOURCES / "assets"
STATUS_COLORS = {"已完成": "#218840", "已恢复": "#218840", "失败": "#cd1d30", "就绪": "#93989e"}
PROJECT_COLOR = "#48474e"
ICON_COLORS = {"new_chat": "#bf1d33", "edit": "#ce1a33", "arrow": "white", "stop": "white"}
PATHS = {
    "new_chat": "M5 3h14a2 2 0 0 1 2 2v11a2 2 0 0 1-2 2h-7l-5 4v-4H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z M12 7v7 M8.5 10.5h7",
    "arrow": "M4 12h16 M13 5l7 7-7 7",
    "stop": "M6 6h12v12H6z",
    "search": "M17 10.5a6.5 6.5 0 1 1-13 0 6.5 6.5 0 1 1 13 0 M15.5 15.5L21 21",
    "folder": "M3 7a2 2 0 0 1 2-2h5l2 2h7a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z",
    "clear": "M4 15l11-11a2 2 0 0 1 3 0l3 3a2 2 0 0 1 0 3L11 20H8l-4-4z M9 10l6 6 M10 20h11",
    "lock": "M5 10h14v10H5z M8 10V7a4 4 0 1 1 8 0v3 M12 14v2",
    "edit": "M4 16L16 4a2 2 0 0 1 3 0l1 1a2 2 0 0 1 0 3L8 20H4z M14 6l4 4",
    "check": "M4 12l5 5L20 6",
    "x": "M6 6l12 12M18 6L6 18",
    "down": "M6 9l6 6 6-6",
    "right": "M9 6l6 6-6 6",
    "minus": "M5 12h14",
    "keyboard": "M3 5h18v14H3zM6 9h.1M10 9h.1M14 9h.1M18 9h.1M7 12h.1M12 12h.1M17 12h.1M9 15h6",
    "refresh": "M20 10a8 8 0 1 0-1 7 M20 4v6h-6",
}


def icon(name: str, color: str | None = None) -> QIcon:
    """按名称和描边颜色绘制矢量路径，返回适合高分屏的 Qt 图标。"""
    color = color or ICON_COLORS.get(name, "#656a77")
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24">'
        f'<path fill="none" stroke="{color}" stroke-width="1.85" stroke-linejoin="round" '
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


def apply_style(app: QApplication) -> None:
    """为传入的桌面应用加载图标和 QSS，资源路径独立于工作区，无返回值。"""
    app.setWindowIcon(project_logo())
    style = (RESOURCES / "easycode.qss").read_text(encoding="utf-8")
    app.setStyleSheet(style.replace("@styles@", ASSETS.as_posix()))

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
    return f'<pre style="margin:0">{safe}</pre>'
