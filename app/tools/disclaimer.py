from PySide6.QtCore import Qt
from qfluentwidgets import InfoBar, InfoBarPosition

from ..card.messagebox_custom import MessageBoxDisclaimer
from module.config import cfg
from module.localization import tr
from module.logger import log
import markdown
import traceback
import sys
import os

# Config key that records the accepted disclaimer (name inherited from March7thAssistant).
DISCLAIMER_KEY = "auto_update"
DISCLAIMER = """- 本程序是免费的开源项目（GPL-3.0），基于 March7thAssistant 分叉。如果你为它付了钱，请立刻退款。

- 本软件仅供学习交流使用，与米哈游 / HoYoverse 无关。使用本软件产生的所有问题与本项目及开发者无关。

- 修改游戏进程（帧率、视场角、防淡出等）或自动操作游戏，可能违反《崩坏：因缘精灵》的用户协议并导致账号受到处罚，请自行判断并承担风险。
"""


def disclaimer(self):
    html_style = """
<style>
a {
    color: #f18cb9;
    font-weight: bold;
}
</style>
"""
    content = DISCLAIMER
    try:
        dialog = MessageBoxDisclaimer("免责声明", html_style + markdown.markdown(content), self.window())
        result = dialog.exec()
    except Exception as e:
        # 用户没有看到免责声明，不能继续运行
        log.error(f"显示免责声明失败：{e}\n{traceback.format_exc()}")
        sys.exit(0)
    if result:
        sys.exit(0)
    try:
        from module.setup.state import save_confirmation
        # The confirmation is stored under the inherited config key "auto_update".
        save_confirmation(cfg, DISCLAIMER_KEY, True)
        # Machine-wide marker that the startup check in module.config looks for.
        if sys.platform == 'win32':
            path = os.path.join(os.environ["ProgramData"], "NanafeyAssistant", "disclaimer")
        else:
            path = os.path.join(os.path.expanduser("~"), ".nanafeyassistant", "disclaimer")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        open(path, 'a').close()
    except Exception as e:
        # 用户已经确认，保存失败不退出：直接退出时用户只会看到一次没有日志的闪退
        log.error(f"保存免责声明确认状态失败：{e}\n{traceback.format_exc()}")
        InfoBar.error(
            title=tr('确认状态保存失败'),
            content=tr('解决前每次启动都要重新确认，任务也无法运行。请检查杀毒软件拦截和目录权限：{error}').format(error=f"{type(e).__name__}: {e}"),
            orient=Qt.Orientation.Horizontal,
            isClosable=True,
            position=InfoBarPosition.TOP,
            duration=-1,
            parent=self.window(),
        )
