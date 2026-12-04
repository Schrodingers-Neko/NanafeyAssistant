from PySide6.QtWidgets import QFileDialog
from qfluentwidgets import FluentIcon as FIF
from qfluentwidgets import PushSettingCard, MessageBox
from app.common.icon import UiIcon
from app.card.switchsettingcard1 import SwitchSettingCard1
from app.card.rangesettingcard1 import RangeSettingCard1
from app.card.expandable_switch_setting_card import ExpandableSwitchSettingCard
from app.card.comboboxsettingcard2 import ComboBoxSettingCard2
from app.card.spinboxsettingcard1 import SpinBoxSettingCard1
from module.config import cfg
from app.common.mascot import Mascot
from app.components.mascot_dialog import add_mascot
from module.localization import tr
from module.logger import log
import os
import sys
from app.content.keys import build_keys


class DownloadCacheCard(PushSettingCard):
    """Where downloaded chunks wait (an update's new files, a pre-download): the game folder by default,
    or a folder on another disk with more room."""

    def __init__(self, parent=None):
        super().__init__(tr("选择…"), FIF.FOLDER, tr("下载缓存位置"), "", parent)
        from app.overview.widgets import LinkButton
        self.resetButton = LinkButton(tr("恢复默认"), self, size=13)
        self.resetButton.clicked.connect(lambda: self.setFolder(""))
        self.hBoxLayout.insertWidget(self.hBoxLayout.indexOf(self.button), self.resetButton)
        self.hBoxLayout.insertSpacing(self.hBoxLayout.indexOf(self.button), 12)
        self.clicked.connect(self.choose)
        self._show(cfg.get_value("download_cache_dir") or "")

    def _show(self, folder):
        self.setContent(tr("{folder}（更改后，已预下载的内容需要重新下载）").format(folder=folder) if folder else
                        tr("游戏文件夹里的 .nanafey-chunks（默认）。磁盘空间不够时，可以换到别的磁盘"))
        self.resetButton.setVisible(bool(folder))

    def choose(self):
        folder = QFileDialog.getExistingDirectory(self.window(), tr("选择下载缓存位置"),
                                                  cfg.get_value("download_cache_dir") or "")
        if folder:
            self.setFolder(os.path.normpath(folder))

    def setFolder(self, folder):
        if (cfg.get_value("download_cache_dir") or "") == folder:
            return
        cfg.set_value("download_cache_dir", folder)
        self._show(folder)


def build(host):
    def choose_launcher_path():
        launcher_path, _ = QFileDialog.getOpenFileName(
            host.card_parent,
            tr("选择启动器路径"),
            "",
            tr("脚本或可执行文件 (*.exe *.bat *.cmd *.ps1)")
        )
        if not launcher_path or cfg.launcher_path == launcher_path:
            return
        cfg.set_value("launcher_path", launcher_path)
        host.launcherPathCard.setContent(launcher_path)

    def confirm_graphics(enabled):
        if not enabled:
            return True
        confirm = MessageBox(
            tr("启用临时降低画质前请确认"),
            tr("此功能仅在执行任务时，由助手启动 Windows 本地游戏才生效；云游戏和已经运行的游戏不会调整。\n\n"
               "目前仅支持已知版本的自定义画质，请先在游戏内将图像质量设为自定义并保存。不会降低帧率、渲染比例或修改抗锯齿。\n\n"
               "任务结束会恢复原有配置，但运行中的游戏不会立即恢复画面，重启游戏后才会应用原画质。助手不会为此自动重启游戏。\n\n"
               "异常退出的备份会在下次启动助手时尝试恢复；如果检测到其它来源修改了设置，将保留备份并提示，避免覆盖你的新配置。"),
            host.window,
        )
        confirm.yesButton.setText(tr("我已了解，继续开启"))
        confirm.cancelButton.setText(tr("取消"))
        add_mascot(confirm, Mascot.SERIOUS)
        return bool(confirm.exec())

    host.startGameTimeoutCard = RangeSettingCard1(
        "start_game_timeout",
        [10, 60],
        UiIcon.CLOCK,
        tr("启动游戏超时时间（分）"),
        "",
        parent=host.card_parent,
    )
    def server_note():
        from module.hna import servers
        detected = servers.detected_label(cfg)
        if detected is None:
            current = tr("无法判断所选客户端的服务器，自动时按国服处理")
        else:
            current = tr("所选客户端：{server}").format(server=tr("国服") if detected.id == "cn" else tr("国际服"))
        return tr("决定主页资讯、账号和游戏下载使用哪个服务器") + " · " + current

    host.gameServerCard = ComboBoxSettingCard2(
        "game_server",
        FIF.GLOBE,
        tr("游戏服务器"),
        server_note(),
        texts={tr("自动（跟随客户端）"): "auto", tr("国服"): "cn", tr("国际服"): "global"},
        parent=host.card_parent,
    )

    def server_changed(_index):
        host.gameServerCard.setContent(server_note())
        home = getattr(host.window, "launcherInterface", None)
        if home is not None:
            home.sourceChanged()

    host.gameServerCard.comboBox.currentIndexChanged.connect(server_changed)

    def region_note():
        # Every server resets at 4:00 of its own time (module.game_day); shown here in this PC's time.
        from module import game_day
        region = game_day.config_region(cfg)
        text = tr("游戏每日刷新：{time}").format(time=game_day.describe(region))
        if region == "cn":
            return text + " · " + tr("国际服时可选择服务器")
        if game_day.setting(cfg) == game_day.AUTO:
            found = game_day.detected_region(None) is not None
            text += " · " + (tr("已按 HoYoLAB 角色识别") if found else tr("按电脑时区推测"))
        return text

    host.gameRegionCard = ComboBoxSettingCard2(
        "game_region",
        FIF.DATE_TIME,
        tr("国际服服务器"),
        region_note(),
        texts={tr("自动"): "auto", tr("美服"): "america", tr("欧服"): "europe", tr("亚服"): "asia",
               tr("港澳台服"): "twhkmo"},
        parent=host.card_parent,
    )

    def refresh_region(*_args):
        from module import game_day
        host.gameRegionCard.setContent(region_note())
        host.gameRegionCard.comboBox.setEnabled(game_day.config_region(cfg) != "cn")
    host.gameRegionCard.comboBox.currentIndexChanged.connect(refresh_region)
    host.gameServerCard.comboBox.currentIndexChanged.connect(refresh_region)
    refresh_region()
    unlocker_note = tr("帧率、视场角、反虚化和下方「HNAUnlocker」分组的总开关，关闭时会先还原正在运行的游戏。"
                       "HNAUnlocker 会修改游戏进程，可能违反游戏的用户协议")
    host.hnaUnlockerCard = ExpandableSwitchSettingCard(
        "hnaunlocker_enable",
        FIF.SPEED_HIGH,
        tr("启用 HNAUnlocker"),
        unlocker_note,
        parent=host.card_parent,
    )
    host.hnaFpsCard = RangeSettingCard1(
        "hnaunlocker_fps",
        [10, 240],
        FIF.SPEED_HIGH,
        tr("帧率上限"),
        "",
        parent=host.card_parent,
    )
    host.hnaFovCard = RangeSettingCard1(
        "hnaunlocker_fov",
        [-60, 60],
        FIF.ZOOM,
        tr("视场角增量（度）"),
        "",
        parent=host.card_parent,
    )
    host.hnaAntiFadeCard = SwitchSettingCard1(
        FIF.VIEW,
        tr("反虚化"),
        tr("低角度和近距离时保持角色不透明"),
        "hnaunlocker_anti_fade",
        parent=host.card_parent,
    )
    host.hnaHeadlessCard = SwitchSettingCard1(
        FIF.HIDE,
        tr("在后台运行 HNAUnlocker"),
        tr("不显示 HNAUnlocker 窗口和托盘图标，游戏退出时自动关闭；需要 HNAUnlocker 0.4.0 或以上"),
        "hnaunlocker_headless",
        parent=host.card_parent,
    )
    host.hnaAutoAttachCard = SwitchSettingCard1(
        FIF.LINK,
        tr("自动附加到已打开的游戏"),
        tr("游戏不是由助手启动时（例如通过官方启动器），自动让 HNAUnlocker 附加到游戏；同一次游戏中失败后不再自动重试。需要 0.5.0 或以上"),
        "hnaunlocker_auto_attach",
        parent=host.card_parent,
    )
    host.hnaExitWithGameCard = SwitchSettingCard1(
        FIF.POWER_BUTTON,
        tr("游戏退出后关闭 HNAUnlocker"),
        "",
        "hnaunlocker_exit_with_game",
        parent=host.card_parent,
    )
    from app.content.hna_setup import build_card as build_hna_setup_card
    host.hnaInstallCard = build_hna_setup_card(host)
    from app.content.game_files import build_cards as build_game_file_cards
    host.gameUpdateCard, host.gameVerifyCard = build_game_file_cards(host)
    host.gameAutoUpdateCard = SwitchSettingCard1(
        FIF.SYNC,
        tr("运行任务前自动更新游戏"),
        tr("计划任务启动游戏前，如果官方有新版本就先更新；没能完成时使用已安装的版本继续运行"),
        "game_auto_update",
        parent=host.card_parent,
    )
    host.updateGameTimeoutCard = RangeSettingCard1(
        "update_game_timeout",
        [1, 24],
        UiIcon.CLOCK,
        tr("更新游戏时限（时）"),
        tr("自动更新超过这个时间就先停下，已下载的部分会保留，下次继续"),
        parent=host.card_parent,
    )
    from app.content.companions_card import CompanionsCard
    host.gameCompanionsCard = CompanionsCard(host.card_parent)
    from module.hna import game_files as files
    host.downloadThreadsCard = SpinBoxSettingCard1(
        "download_threads", FIF.SPEED_HIGH, tr("下载线程数"),
        tr("更新、修复和预下载时同时下载的分块数。网络或硬盘较慢时可以调低"),
        default=files.DEFAULT_THREADS, minimum=files.THREADS_RANGE[0], maximum=files.THREADS_RANGE[1],
        parent=host.card_parent,
    )
    host.downloadSpeedLimitCard = SpinBoxSettingCard1(
        "download_speed_limit", FIF.SPEED_MEDIUM, tr("下载限速（MB/s）"),
        tr("所有下载合计不超过这个速度；0 表示不限速。下一次下载开始时生效"),
        default=0, minimum=files.SPEED_RANGE[0], maximum=files.SPEED_RANGE[1],
        parent=host.card_parent,
    )
    host.downloadSpeedLimitCard.spinBox.setSpecialValueText(tr("不限速"))
    host.downloadCacheCard = DownloadCacheCard(host.card_parent)
    host.launcherPathCard = PushSettingCard(
        tr('修改'),
        FIF.GAME,
        tr("启动器路径"),
        cfg.launcher_path,
        parent=host.card_parent,
    )
    host.autoSetResolutionEnableCard = SwitchSettingCard1(
        FIF.FULL_SCREEN,
        tr('启用自动修改分辨率并关闭自动 HDR'),
        tr("通过软件启动游戏会自动修改 1920x1080 分辨率并关闭自动 HDR，不影响手动启动游戏（支持国服和国际服）"),
        "auto_set_resolution_enable",
        parent=host.card_parent,
    )
    host.autoLowerGraphicsCard = SwitchSettingCard1(
        FIF.SPEED_HIGH,
        tr("任务期间自动降低画质"),
        tr("默认关闭，仅调整助手启动的 Windows 本地游戏；恢复的画质在重启游戏后生效"),
        "auto_lower_graphics_enable",
        confirm=confirm_graphics,
        parent=host.card_parent,
    )
    host.gameOptimizationCard = SwitchSettingCard1(
        FIF.GAME, tr("启用游戏优化"),
        tr("控制自动战斗检测及本地游戏的分辨率与画质调整"),
        "game_optimization_enable",
        parent=host.card_parent,
    )
    host.autoBattleDetectEnableCard = SwitchSettingCard1(
        FIF.ROBOT,
        tr('启用自动战斗和二倍速检测'),
        tr("战斗时检测并补开自动战斗和二倍速"),
        "auto_battle_detect_enable",
        parent=host.card_parent,
    )
    def refresh_game_optimization_options(*_args):
        enabled = host.gameOptimizationCard.switchButton.isChecked()
        host.autoBattleDetectEnableCard.setEnabled(enabled)
        host.autoSetResolutionEnableCard.setEnabled(enabled)
        host.autoLowerGraphicsCard.setEnabled(enabled and sys.platform == 'win32')
    host.gameOptimizationCard.switchButton.checkedChanged.connect(refresh_game_optimization_options)
    refresh_game_optimization_options()
    host.launcherPathCard.clicked.connect(choose_launcher_path)
    build_keys(host, "game")
    def refresh_unlocker_options(*_args):
        # 启用 HNAUnlocker is the master switch: everything below it only matters while it's on. The
        # program card (install / update) stays usable, so HNAUnlocker can be installed before turning it on.
        # While HNAUnlocker isn't installed (never, or uninstalled) all of it is grey; the switch keeps its
        # value, so reinstalling brings back what was there.
        from module.hna import unlocker
        try:
            installed = unlocker.resolve_path(cfg) is not None
        except Exception as error:
            log.warning(f"查找 HNAUnlocker 失败：{error}")
            installed = True  # Don't lock the settings over a failed lookup.
        host.hnaUnlockerCard.switchButton.setEnabled(installed)
        host.hnaUnlockerCard.card.setContent(unlocker_note if installed else tr("未安装 HNAUnlocker，安装后可用"))
        enabled = installed and host.hnaUnlockerCard.getSwitchState()
        for card in (host.hnaFpsCard, host.hnaFovCard, host.hnaAntiFadeCard, host.hnaHeadlessCard,
                     host.hnaAutoAttachCard):
            card.setEnabled(enabled)
        # Headless HNAUnlocker always exits with the game, so the switch only matters in window mode.
        host.hnaExitWithGameCard.setEnabled(enabled and not host.hnaHeadlessCard.switchButton.isChecked())
    host.hnaHeadlessCard.switchButton.checkedChanged.connect(refresh_unlocker_options)
    host.hnaUnlockerCard.switchChanged.connect(refresh_unlocker_options)

    def confirm_unlocker_risk():
        from app.tools import risk_consent
        return risk_consent.confirm("hnaunlocker", host.hnaUnlockerCard)
    host.hnaUnlockerCard.confirmEnable = confirm_unlocker_risk
    host.refresh_unlocker_options = refresh_unlocker_options  # Also after a change made elsewhere (Home).
    refresh_unlocker_options()

    def refresh_options():
        refresh_game_optimization_options()
        refresh_unlocker_options()
        host.hnaInstallCard.refresh_status()
        host.gameFiles.refresh()  # The game path may have changed.
        host.gameServerCard.setContent(server_note())  # The game path may have changed.
        refresh_region()
        host.refresh_detected_keys(host.auto_detect_game_hotkeys_enableCard.switchButton.isChecked())

    host.refresh_options = refresh_options
    return host.finish("game", (
        ("hnaUnlockerCard", ('hnaFpsCard', 'hnaFovCard', 'hnaAntiFadeCard')),
    ))
