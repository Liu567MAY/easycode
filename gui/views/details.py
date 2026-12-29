"""根据运行中的实际事件渲染详情、上下文用量和回执。"""

from datetime import datetime
from html import escape

from PySide6.QtCore import QSize
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import QListWidget, QListWidgetItem, QWidget

from gui.layouts.details import setup_details, timeline_row
from gui.styles.theme import tool_icon


class Timeline(QListWidget):
    def resizeEvent(self, event: QResizeEvent) -> None:
        """接收尺寸事件，按当前视口重排隐藏时创建的时间行，避免时间列留在屏外，无返回值。"""
        super().resizeEvent(event)
        self.doItemsLayout()


class RunDetails(QWidget):
    def __init__(self) -> None:
        """无参数，初始化运行详情栏，无返回值。"""
        super().__init__(objectName="details")
        self.timeline = Timeline(objectName="timeline")
        setup_details(self)

    def show_usage(self, tokens: int, budget: int, covered: int) -> None:
        """根据估算用量、输入预算及已纳入摘要的消息数更新进度，无返回值。"""
        self.gauge.setRange(0, budget)
        self.gauge.setValue(min(tokens, budget))
        self.usage.setText(f"约 {tokens:,} / {budget:,} tokens")
        self.compression.setText(f"已摘要 {covered} 条消息" if covered else "未生成摘要")

    def reset_run(self) -> None:
        """清除上次运行的编号和回执，无参数，无返回值。"""
        self.timeline.clear()
        self.timeline.hide()
        self.run_id.clear()
        self.receipts.clear()
        self.count.setText("0")
        self.empty.show()

    def record(self, action: str) -> None:
        """记录实际发生的阶段和本地时间，无返回值。"""
        time = datetime.now().strftime("%H:%M:%S")
        item = QListWidgetItem()
        item.setSizeHint(QSize(0, 32))
        self.timeline.addItem(item)
        self.timeline.setItemWidget(item, timeline_row(action, time))
        self.timeline.setFixedHeight(item.sizeHint().height() * min(self.timeline.count(), 5))
        self.timeline.show()
        self.timeline.scrollToBottom()

    def add_tool(self, name: str, detail: str, success: bool) -> None:
        """按工具名称、简短说明和结果添加一条回执，无返回值。"""
        self.empty.hide()
        mark = tool_icon(success)
        item = QListWidgetItem(mark, name + ("\n" + detail if detail else ""))
        item.setToolTip(escape(item.text()))
        self.receipts.addItem(item)
        self.receipts.scrollToBottom()
        self.count.setText(str(self.receipts.count()))
