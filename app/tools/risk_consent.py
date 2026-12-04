"""The one-time risk confirmation for features that change or operate the game (see module/consent.py).

`confirm` shows it only while the risk isn't confirmed yet, and records a yes. It never runs on its own:
each caller shows it when the user turns to the feature (a switch, a button), never in unattended runs.
"""
from dataclasses import dataclass

from qfluentwidgets import MessageBox

from app.common.mascot import Mascot
from app.components.mascot_dialog import add_mascot
from module import consent
from module.config import cfg
from module.localization import tr
from module.logger import log


@dataclass(frozen=True)
class Risk:
    title: str
    body: str
    accept: str
    decline: str


def _risks():
    # Built on each call so the text follows the current language.
    return {
        "hnaunlocker": Risk(
            title=tr("使用 HNAUnlocker 前请确认"),
            body=tr("HNAUnlocker 是独立的开源程序（GPL-3.0），不是米哈游 / HoYoverse 的官方工具。"
                    "它会在游戏运行时修改游戏进程，用来调整帧率上限、视场角和反虚化。\n\n"
                    "使用前请了解：\n\n"
                    "• 修改游戏进程可能违反《崩坏：因缘精灵》的用户协议，账号可能因此受到处罚。\n"
                    "• 启用后，助手启动游戏时会使用它，也会附加到用其他方式打开的游戏（可在设置中关闭）。\n"
                    "• 游戏更新后，HNAUnlocker 可能要更新才能继续使用。\n\n"
                    "不启用时，助手直接启动游戏，不修改游戏进程。之后随时可以在「设置 → 游戏与启动」中开启或关闭。"),
            accept=tr("我已了解，启用"),
            decline=tr("不启用"),
        ),
    }


def accepted(name, config=cfg) -> bool:
    return consent.accepted(config, name)


def _ask(risk, parent) -> bool:
    """The modal dialog itself (tests replace it: a real one would wait forever)."""
    box = MessageBox(risk.title, risk.body, parent.window() if parent is not None else None)
    box.yesButton.setText(risk.accept)
    box.cancelButton.setText(risk.decline)
    add_mascot(box, Mascot.SERIOUS)
    return bool(box.exec())


def confirm(name, parent, config=cfg) -> bool:
    """True when the risk is confirmed: already, or by the user's yes in the dialog shown now."""
    if consent.accepted(config, name):
        return True
    if not _ask(_risks()[name], parent):
        log.info(f"未确认使用风险：{name}")
        return False
    consent.accept(config, name)
    log.info(f"已确认使用风险：{name}")
    return True
