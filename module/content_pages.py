"""Desktop content order. Names are source-language msgids, translated at display time."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Group:
    id: str
    title: str
    collapsed: bool = False


@dataclass(frozen=True)
class Page:
    id: str
    name: str
    kind: str
    icon: str
    task_group: str
    groups: tuple[Group, ...]


PAGES = (
    Page("run_mode", "运行方式", "setting", "FIF.CONNECT", "", (
        Group("header", "运行方式"),
        Group("local", "本地客户端"),
    )),
    Page("game", "游戏与启动", "setting", "FIF.GAME", "", (
        Group("launch", "启动游戏"),
        Group("hnaunlocker", "HNAUnlocker"),
        Group("companions", "随游戏启动"),
        Group("files", "游戏文件"),
        Group("optimization", "游戏优化"),
        Group("keys", "游戏内按键"),
    )),
    Page("after_run", "任务结束后", "setting", "FIF.POWER_BUTTON", "", (
        Group("actions", "完成后操作"),
    )),
    Page("notify", "消息推送", "setting", "FIF.RINGER", "", (
        Group("header", "消息推送"),
        Group("channels", "已添加的渠道"),
        Group("content", "推送内容"),
    )),
    Page("hotkeys", "快捷键", "setting", "UiIcon.KEYBOARD", "", (
        Group("keys", "全局热键"),
        Group("screenshot", "游戏截图"),
    )),
    Page("appearance", "外观与窗口", "setting", "FIF.PALETTE", "", (
        Group("appearance", "外观"),
        Group("window", "窗口"),
    )),
    Page("update", "更新", "setting", "FIF.UPDATE", "", (
        Group("source", "更新源"),
    )),
    Page("data", "数据与备份", "setting", "FIF.FOLDER", "", (
        Group("folder", "数据文件夹"),
        Group("backup", "备份与恢复"),
        Group("diagnostics", "导出排查包"),
    )),
    Page("advanced", "高级", "setting", "FIF.SETTING", "", (
        Group("general", "高级"),
        Group("permissions", "启动与权限"),
        Group("privacy", "隐私"),
    )),
    Page("about", "关于", "setting", "FIF.INFO", "", (
        Group("header", "关于"),
        Group("project", "社区与工具"),
    )),
    Page("run", "运行", "page", "FIF.PLAY", "", (
        Group("schedule", "定时计划"),
    )),
)

PAGE_BY_ID = {page.id: page for page in PAGES}
GROUP_BY_ID = {(page.id, group.id): group for page in PAGES for group in page.groups}
