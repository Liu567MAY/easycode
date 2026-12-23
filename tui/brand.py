"""欢迎页使用项目原图和两种宽度的终端字标。"""

from pathlib import Path

from PIL import Image as PNG
from textual_image.widget import Image

TITLE = "Easy[#ff364f]C[/]ode"
PIXEL_TITLE = """███████                         [#f52240] ▄████▄[/]              ██
██       ▄▄▄▄▄   ▄▄▄▄▄▄ ▄▄   ▄▄ [#f52240]██▀  ▀▀[/]  ▄▄▄▄▄   ▄▄▄▄██  ▄▄▄▄▄
██████   ▀▀▀▀██ ██▀▀▀▀  ██   ██ [#f52240]██     [/] ██▀▀▀██ ██▀▀▀██ ██▀▀▀██
██      ▄█▀▀▀██  ▀▀▀▀█▄ ▀█▄ ▄█▀ [#f52240]██▄  ▄▄[/] ██   ██ ██   ██ ██▀▀▀▀▀
███████ ▀█▄▄▄██ ▄█████▀   ▀██▀  [#f52240] ▀████▀[/] ▀█████▀ ▀██████ ▀█████▀
                         ▄██▀"""


SMALL_TITLE = """█▀▀▀ ▄▀▀▄ ▄▀▀▀ █  █ [#ff364f]▄▀▀▄[/] ▄▀▀▄    █ ▄▀▀▄
█▀▀  ▄▀▀█ ▀▀▀▄ ▀▄▄█ [#ff364f]█   [/] █  █ ▄▀▀█ █▀▀▀
▀▀▀▀ ▀▀▀▀ ▀▀▀   ▄▄▀ [#ff364f]▀▄▄▀[/] ▀▄▄▀ ▀▄▄█ ▀▄▄▀"""


def mascot() -> Image:
    """只在显示时裁去原图四周的深色留白。"""
    with PNG.open(Path(__file__).with_name("snowman.png")) as source:
        return Image(source.crop((392, 278, 918, 960)), id="mascot")
