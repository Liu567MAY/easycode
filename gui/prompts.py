"""桌面端共享的快捷提示词，只写入本机的 .easycode 目录。"""

from pathlib import Path
from tempfile import NamedTemporaryFile

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter


class QuickPrompt(BaseModel):
    """标题和简介用于展示，正文是填入输入框的完整内容。"""

    model_config = ConfigDict(frozen=True, str_strip_whitespace=True, str_min_length=1)
    title: str = Field(max_length=40)
    description: str = Field(max_length=100)
    content: str


PROMPTS = TypeAdapter(list[QuickPrompt])
DEFAULTS = (
    QuickPrompt(
        title="解释代码", description="用通俗易懂的方式解释这段代码",
        content="请用通俗易懂的语言解释下面的代码，按执行顺序说明关键步骤，并举一个输入和输出的例子。",
    ),
    QuickPrompt(
        title="优化代码", description="优化代码性能、可读性和结构",
        content="请检查下面代码的性能、可读性和结构，在保持现有行为的前提下给出优化建议和修改示例。",
    ),
    QuickPrompt(
        title="生成注释", description="添加清晰、规范的中文注释",
        content="请为下面的代码补充中文注释，说明函数的用途、参数、返回值和关键设计原因，保留原有逻辑。",
    ),
    QuickPrompt(
        title="编写测试", description="为代码生成合适的单元测试",
        content="请参考项目已有的测试风格，为下面的代码编写单元测试，覆盖正常输入、边界情况和异常分支。",
    ),
)


def _check_path(path: Path) -> None:
    """检查提示词文件的实际路径，拒绝链接及非普通文件，无返回值。"""
    if path.resolve() != path or (path.exists() and (not path.is_file() or path.stat().st_nlink > 1)):
        raise ValueError("提示词路径不可用")


def load_prompts(path: Path) -> list[QuickPrompt]:
    """从指定文件校验并读取提示词，仅首次没有文件时返回示例，保留用户保存的空列表。"""
    _check_path(path)
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        return list(DEFAULTS)
    return PROMPTS.validate_json(data)


def save_prompts(path: Path, prompts: list[QuickPrompt]) -> None:
    """把提示词写入指定目录的临时文件，成功后原子替换目标文件，无返回值。"""
    _check_path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    stream = NamedTemporaryFile(dir=path.parent, delete=False)
    temporary = Path(stream.name)
    try:
        with stream:
            stream.write(PROMPTS.dump_json(prompts, indent=2))
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
