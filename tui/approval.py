"""展示宿主生成的操作预览，收集一次性审批决定。"""

from rich.text import Text
from textual import events
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Static


def format_preview(preview: str) -> Text:
    """将控制字符显示为转义文本，防止文件正文改变终端显示或伪造按钮。"""
    text = Text(overflow="fold")
    for line in preview.split("\n"):
        safe = "".join(c if c.isprintable() or c == "\t" else ascii(c)[1:-1] for c in line)
        style = ""
        if line.startswith("+"):
            style = "#85d7ad"
        elif line.startswith("-"):
            style = "#ff7888"
        elif line.startswith("@@"):
            style = "#96c6ff"
        text.append(safe + "\n", style)
    text.remove_suffix("\n")
    return text


class ApprovalScreen(ModalScreen[bool]):
    """每次只审批当前预览，默认焦点放在拒绝按钮上。"""
    AUTO_FOCUS = "#deny"
    BINDINGS = [("escape", "deny", "拒绝")]

    def __init__(self, preview: str):
        super().__init__()
        self.preview = preview

    def compose(self) -> ComposeResult:
        with Vertical(id="approval"):
            yield Static("确认本次操作 · Ctrl+C 取消任务", id="approval-title")
            with VerticalScroll(id="approval-scroll"):
                yield Static(format_preview(self.preview), id="preview", markup=False)
            with Horizontal(id="approval-actions"):
                yield Button("拒绝 (Esc)", id="deny", flat=True)
                yield Button("允许一次", id="allow", flat=True)

    def on_resize(self, event: events.Resize) -> None:
        self.set_class(event.size.height < 14 or event.size.width < 48, "compact")

    def action_deny(self) -> None:
        self.dismiss(False)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self.dismiss(event.button.id == "allow")
