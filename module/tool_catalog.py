from dataclasses import dataclass


@dataclass(frozen=True)
class Tool:
    id: str
    name: str
    description: str
    widget: str
    icon: str


TOOLS = (
    Tool("gallery", "截图库", "查看用截图快捷键保存的游戏截图", "galleryCard", "FIF.PHOTO"),
    Tool("screenshot", "游戏截图", "检查程序获取的图像是否正确，支持OCR识别文字（可用于自行排查异常）", "gameScreenshotCard", "FIF.CAMERA"),
    Tool("desktop_twin", "桌面分身", "在独立的 Windows 桌面中运行小助手和游戏", "desktopTwinCard", "FIF.APPLICATION"),
)
TOOL_BY_ID = {tool.id: tool for tool in TOOLS}
