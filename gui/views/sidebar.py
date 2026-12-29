"""会话标题、更新时间和搜索结果的展示与选择。"""

from datetime import date, datetime
from html import escape
from pathlib import Path

from PySide6.QtCore import QModelIndex, QSize, Qt, Signal
from PySide6.QtGui import QFont, QPainter
from PySide6.QtWidgets import QListWidgetItem, QStyle, QStyledItemDelegate, QStyleOptionViewItem, QWidget

from coding_agent.session.model import Session
from gui.layouts.sidebar import setup_sidebar
from gui.styles.theme import icon

TIME_ROLE = Qt.ItemDataRole.UserRole + 1


def session_time(updated: datetime, today: date) -> str:
    """按本地更新时间和今天的日期返回适合侧栏的时间标签。"""
    days = (today - updated.date()).days
    if days == 0:
        return updated.strftime("%H:%M")
    if days == 1:
        return updated.strftime("昨天 %H:%M")
    return updated.strftime("%m/%d" if today.year == updated.year else "%Y/%m/%d")


class SessionRow(QStyledItemDelegate):
    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        """按视图样式和会话索引绘制当前行，优先留足时间列，长标题省略，无返回值。"""
        style = QStyleOptionViewItem(option)
        self.initStyleOption(style, index)
        title = style.text
        style.text = ""
        style.widget.style().drawControl(QStyle.ControlElement.CE_ItemViewItem, style, painter, style.widget)
        painter.save()
        rect = option.rect.adjusted(27, 0, -8, 0)
        selected = bool(style.state & QStyle.StateFlag.State_Selected)
        color = style.palette.highlightedText() if selected else style.palette.text()
        if selected:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setBrush(color)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(option.rect.left() + 10, option.rect.center().y() - 2, 6, 6)
        time = index.data(TIME_ROLE)
        font = QFont(style.font)
        font.setPixelSize(11)
        painter.setFont(font)
        painter.setPen(style.palette.placeholderText().color())
        painter.drawText(rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, time)
        width = rect.width() - painter.fontMetrics().horizontalAdvance(time) - 10
        painter.setFont(style.font)
        painter.setPen(color.color())
        text = painter.fontMetrics().elidedText(title, Qt.TextElideMode.ElideRight, max(0, width))
        painter.drawText(rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, text)
        painter.restore()


class Sessions(QWidget):
    selected = Signal(str)

    def __init__(self, workspace: Path) -> None:
        """按当前工作区创建可折叠的项目导航，无返回值。"""
        super().__init__(objectName="sidebar")
        setup_sidebar(self, workspace)
        self.items.setItemDelegate(SessionRow(self.items))
        self.items.itemClicked.connect(self.choose)
        self.items.itemActivated.connect(self.choose)
        self.search.textChanged.connect(self.filter_sessions)
        self.project.toggled.connect(self.toggle_project)
        self.create.clicked.connect(lambda: self.project.setChecked(True))
        self.toggle_project(True)

    def toggle_project(self, expanded: bool) -> None:
        """根据展开状态同步箭头、会话和空列表提示，不改变当前会话，无返回值。"""
        direction = "down" if expanded else "right"
        self.chevron.setPixmap(icon(direction).pixmap(13, 13))
        self.items.setVisible(expanded)
        self.empty.setVisible(expanded and bool(self.empty.text()))

    def choose(self, item: QListWidgetItem) -> None:
        """从被激活的会话行发出编号，无返回值。"""
        self.selected.emit(item.data(Qt.ItemDataRole.UserRole))

    def populate(self, sessions: list[Session], current: Session | None) -> None:
        """按传入的更新时间顺序展示会话，选中当前会话，无返回值。"""
        today = date.today()
        self.items.clear()
        for session in sessions:
            title = " ".join(session.title.split()) or "新会话"
            item = QListWidgetItem(title)
            item.setSizeHint(QSize(0, 32))
            item.setData(Qt.ItemDataRole.UserRole, session.id)
            local = session.updated_at.astimezone()
            item.setData(TIME_ROLE, session_time(local, today))
            item.setToolTip(f"<b>{escape(title)}</b><br>{session.id}<br>{local:%Y-%m-%d %H:%M}")
            self.items.addItem(item)
            if current and session.id == current.id:
                self.items.setCurrentItem(item)
        self.filter_sessions(self.search.text())

    def filter_sessions(self, text: str) -> None:
        """按输入文字匹配标题或会话编号，搜索时自动展开项目，无返回值。"""
        query = text.strip().casefold()
        if query:
            self.project.setChecked(True)
        count = 0
        for row in range(self.items.count()):
            item = self.items.item(row)
            found = query in item.text().casefold() or query in item.data(Qt.ItemDataRole.UserRole)
            item.setHidden(not found)
            count += found
        empty = "没有匹配的会话" if query else "暂无历史会话"
        self.empty.setText("" if count else empty)
        self.empty.setVisible(self.project.isChecked() and not count)
