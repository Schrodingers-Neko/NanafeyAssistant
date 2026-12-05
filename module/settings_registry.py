"""Metadata for the existing desktop settings. Importing this module only reads Python data."""
from dataclasses import KW_ONLY, dataclass
from enum import StrEnum
from functools import partial

from module.channel_catalog import CHANNELS
from module.content_pages import GROUP_BY_ID, PAGE_BY_ID


class Scope(StrEnum):
    GLOBAL = 'GLOBAL'
    PLAN = 'PLAN'
    STATE = 'STATE'
    SECRET = 'SECRET'


@dataclass(frozen=True)
class Setting:
    widget: str  # Attribute path on the page host, empty for controls supplied by the page.
    title: str
    page: str
    section: str
    keys: tuple[str, ...] = ()
    _: KW_ONLY
    link_id: str = ''  # Stable link for actions without a configuration key.
    scope: Scope
    state_keys: tuple[str, ...] = ()
    secret_keys: tuple[str, ...] = ()
    keywords: tuple[str, ...] = ()

    role: str = 'card'
    doc: str = ''

    @property
    def id(self):
        return self.keys[0] if self.keys else (self.link_id or self.widget)

    @property
    def destination(self):
        page = PAGE_BY_ID[self.page]
        group = GROUP_BY_ID[self.page, self.section]
        prefix = {'setting': '设置', 'task': '任务'}.get(page.kind)
        return ' › '.join(filter(None, (prefix, page.name, group.title)))

    @property
    def link(self):
        if self.page == 'run':
            return 'run:schedule'
        if PAGE_BY_ID[self.page].kind == 'task':
            return f'task:{self.page}#{self.id}'
        return f'setting:{self.id}'

    def key_scope(self, key: str) -> Scope:
        if key in self.state_keys:
            return Scope.STATE
        if key in self.secret_keys:
            return Scope.SECRET
        return self.scope


_plan = partial(Setting, scope=Scope.PLAN)
_global = partial(Setting, scope=Scope.GLOBAL)


def _channel(channel):
    title = f'启用 {channel.name} 通知'
    yield _global('', title, 'notify', 'channels', (channel.enable_key,), role='channel')
    for field in channel.fields:
        yield _global('', field.label, 'notify', 'channels', (field.key,), role='channel',
                      scope=Scope.SECRET if field.secret else Scope.GLOBAL)
    if channel.id == 'qqbot':
        yield _global('', '自动绑定收件标识', 'notify', 'channels', (), role='channel', link_id='qqbot_bind')


SETTINGS = (
    # 程序
    _global('setupWizardCard', '首次配置向导', 'advanced', 'general', link_id='setup_wizard'),
    _global('logLevelCard', '日志等级', 'advanced', 'general', ('log_level',), doc='doc:Tutorial#日志等级'),
    _global('startGameTimeoutCard', '启动游戏超时时间（分）', 'game', 'launch', ('start_game_timeout',)),
    _global('pauseAfterSuccess', '成功后暂停程序', 'after_run', 'actions', ('pause_after_success',)),
    _global('exitAfterFailure', '失败后直接退出', 'after_run', 'actions', ('exit_after_failure',)),
    _global('afterFinishCard', '任务完成后', 'after_run', 'actions', ('after_finish',), doc='doc:Tutorial#任务完成后'),
    _global('ScriptPathCard', '脚本或程序路径(选择运行脚本时生效)', 'after_run', 'actions', ('script_path',)),
    _global('exitAppAfterSuccess', '任务全部成功后关闭助手', 'after_run', 'actions', ('exit_app_after_success',)),
    _global('playAudioCard', '声音提示', 'after_run', 'actions', ('play_audio',)),
    _global('', '定时计划', 'run', 'schedule', ('scheduled_tasks',), role='action', doc='doc:Tutorial#定时运行'),
    _global('homeBackgroundCard', '主页背景', 'appearance', 'appearance', ('home_background_path',)),
    _global('homeVideoCard', '动态背景', 'appearance', 'appearance', ('home_video_background',)),
    _global('overviewBackgroundCard', '问候区背景图', 'appearance', 'appearance', ('banner_path',)),
    _global('overviewMascotCard', '显示 Q 版小人', 'appearance', 'appearance', ('overview_show_mascot',)),
    _global('themeCard', '界面主题', 'appearance', 'appearance', ('ui_theme',)),
    _global('closeWindowActionCard', '关闭窗口时', 'appearance', 'window', ('close_window_action',)),
    _global('windowMemoryCard', '窗口记忆', 'appearance', 'window', ('window_memory',)),
    _global('startupPageCard', '启动时打开', 'appearance', 'window', ('startup_page',)),

    # 游戏连接
    _global('', '游戏运行位置', 'run_mode', 'header',
        ('control_backend', 'ui_profile'), role='header'),
    _global('gamePathCard', '游戏路径', 'run_mode', 'local', ('game_path',)),
    _global('gamePathCard.launchMethodCard', '游戏启动方式', 'run_mode', 'local', ('game_launch_method',)),
    _global('autoSetGamePathEnableCard', '启用自动配置游戏路径', 'run_mode', 'local',
        ('auto_set_game_path_enable',)),
    _global('gameServerCard', '游戏服务器', 'game', 'launch', ('game_server',),
        keywords=('国服', '国际服', 'CN', 'Global', 'server')),
    _global('gameRegionCard', '国际服服务器', 'game', 'launch', ('game_region',),
        keywords=('每日刷新', '刷新时间', '美服', '欧服', '亚服', '港澳台服', 'region', 'reset')),
    _global('hnaUnlockerCard', '启用 HNAUnlocker', 'game', 'launch', ('hnaunlocker_enable',)),
    _global('hnaFpsCard', '帧率上限', 'game', 'launch', ('hnaunlocker_fps',)),
    _global('hnaFovCard', '视场角增量（度）', 'game', 'launch', ('hnaunlocker_fov',)),
    _global('hnaAntiFadeCard', '反虚化', 'game', 'launch', ('hnaunlocker_anti_fade',)),
    # HNAUnlocker itself (the game settings above sit inside 启用 HNAUnlocker).
    _global('hnaInstallCard', 'HNAUnlocker 程序', 'game', 'hnaunlocker', link_id='hnaunlocker_install',
        keywords=('安装', '更新', '卸载', 'install', 'update', 'uninstall')),
    _global('hnaHeadlessCard', '在后台运行 HNAUnlocker', 'game', 'hnaunlocker', ('hnaunlocker_headless',)),
    _global('hnaAutoAttachCard', '自动附加到已打开的游戏', 'game', 'hnaunlocker', ('hnaunlocker_auto_attach',),
        keywords=('附加', 'attach', '官方启动器')),
    _global('hnaExitWithGameCard', '游戏退出后关闭 HNAUnlocker', 'game', 'hnaunlocker', ('hnaunlocker_exit_with_game',)),
    _global('launcherPathCard', '启动器路径', 'game', 'launch', ('launcher_path',)),
    _global('gameCompanionsCard', '随游戏启动的程序', 'game', 'companions', ('game_companions',),
        keywords=('随游戏启动', '附加程序', '同时启动', 'companion', 'additional program', 'launch with game')),
    _global('gameUpdateCard', '游戏版本', 'game', 'files', link_id='game_update',
        keywords=('更新', '预下载', 'update', 'pre-download', 'version')),
    _global('gameVerifyCard', '校验游戏文件', 'game', 'files', link_id='game_verify',
        keywords=('修复', '校验', 'verify', 'repair', 'integrity')),
    _global('gameAutoUpdateCard', '运行任务前自动更新游戏', 'game', 'files', ('game_auto_update',),
        keywords=('更新', 'update', 'auto')),
    _global('updateGameTimeoutCard', '更新游戏时限（时）', 'game', 'files', ('update_game_timeout',)),
    _global('downloadThreadsCard', '下载线程数', 'game', 'files', ('download_threads',),
        keywords=('下载', '线程', 'download', 'threads')),
    _global('downloadSpeedLimitCard', '下载限速（MB/s）', 'game', 'files', ('download_speed_limit',),
        keywords=('下载', '限速', '速度', 'download', 'speed', 'limit')),
    _global('downloadCacheCard', '下载缓存位置', 'game', 'files', ('download_cache_dir',),
        keywords=('下载', '缓存', 'download', 'cache', 'folder')),
    _global('autoSetResolutionEnableCard', '启用自动修改分辨率并关闭自动 HDR', 'game', 'optimization',
        ('auto_set_resolution_enable',)),
    _global('autoLowerGraphicsCard', '任务期间自动降低画质', 'game', 'optimization', ('auto_lower_graphics_enable',)),
    _global('useBackgroundScreenshotCard', '优先使用后台截图', 'run_mode', 'local', ('use_background_screenshot',), doc='doc:Background#windows-后台模式'),
    _global('localControlModeCard', '本地操作模式', 'run_mode', 'local', ('local_control_mode',),
        keywords=('后台', '挂机', '不占鼠标'), doc='doc:Background#windows-后台模式'),
    _global('backgroundMouseProtectionCard', '重试失败时短暂锁定鼠标', 'run_mode', 'local',
        ('background_mouse_protection',), doc='doc:Background#对鼠标和键盘的影响'),

    # 推送
    _global('notifyMasterEnableCard', '启用消息推送', 'notify', 'header', ('notification_enable',), doc='doc:Tutorial#消息推送'),
    _global('testNotifyCard', '测试消息推送', 'notify', 'header', ()),
    _global('notifyLevelCard', '通知级别', 'notify', 'content', ('notify_level',)),
    _global('notifyMergeCard', '通知合并', 'notify', 'content', ('notify_merge',)),
    _global('notifyImageEnableCard', '推送图片', 'notify', 'content', ('notify_send_images',)),
    _global('notifyTemplateCard', '消息推送格式', 'notify', 'content', ('notify_template',)),
    _global('', '已添加的渠道', 'notify', 'channels', ('notification_added_channels',), role='channel'),
    *(item for channel in CHANNELS for item in _channel(channel)),

    # 杂项
    _global('gameOptimizationCard', '启用游戏优化', 'game', 'optimization', ('game_optimization_enable',)),
    _global('autoBattleDetectEnableCard', '启用自动战斗和二倍速检测', 'game', 'optimization', ('auto_battle_detect_enable',)),
    _global('ocrGpuAccelerationCard', 'OCR 加速模式', 'advanced', 'general', ('ocr_gpu_acceleration',)),
    _global('autostartCard', '在用户登录时启动', 'advanced', 'permissions',
        ('autostart_open_gui', 'autostart_minimize', 'autostart_gui_task', 'autostart_headless_task')),
    _global('uacFreeCard', '免 UAC 运行', 'advanced', 'permissions'),
    _global('desktopShortcutCard', '桌面快捷方式', 'advanced', 'permissions'),
    _global('debugModeEnableCard', '启用调试模式', 'advanced', 'general', ('debug_mode_enable',)),

    _global('auto_detect_game_hotkeys_enableCard', '自动识别游戏按键', 'game', 'keys', ('auto_detect_game_hotkeys_enable',)),
    _global('hotkey_interactCard', '交互', 'game', 'keys', ('hotkey_interact',)),
    _global('hotkey_character_detailsCard', '战斗内角色详情', 'game', 'keys', ('hotkey_character_details',)),
    _global('hotkey_techniqueCard', '秘技（只对清体力和逐光捡金场景生效）', 'game', 'keys', ('hotkey_technique',)),
    _global('hotkey_mapCard', '地图', 'game', 'keys', ('hotkey_map',)),
    _global('hotkey_warpCard', '跃迁', 'game', 'keys', ('hotkey_warp',)),
    _global('hotkey_messageCard', '短信', 'game', 'keys', ('hotkey_message',)),
    _global('hotkey_auto_battleCard', '自动战斗', 'game', 'keys', ('hotkey_auto_battle',)),
    _global('hotkey_stop_taskCard', '停止任务（全局热键，支持后台）', 'hotkeys', 'keys', ('hotkey_stop_task',)),
    _global('hotkey_pause_taskCard', '暂停/继续任务（全局热键，支持后台）', 'hotkeys', 'keys', ('hotkey_pause_task',)),
    _global('screenshotHotkeyEnableCard', '截图快捷键', 'hotkeys', 'screenshot', ('screenshot_hotkey_enable',),
        keywords=('截图', '截屏', 'screenshot', 'F12')),
    _global('hotkey_screenshotCard', '截图按键', 'hotkeys', 'screenshot', ('hotkey_screenshot',),
        keywords=('截图', 'screenshot')),
    _global('screenshotFolderCard', '截图保存位置', 'hotkeys', 'screenshot', ('screenshot_folder',),
        keywords=('截图', '文件夹', 'screenshot', 'folder')),

    # 数据
    _global('folderCard', '数据文件夹', 'data', 'folder', doc='doc:Tutorial#数据保存在哪里', link_id='DataGroup.folderCard'),
    _global('backupCard', '备份数据', 'data', 'backup', link_id='DataGroup.backupCard'),
    _global('restoreCard', '从备份恢复', 'data', 'backup', link_id='DataGroup.restoreCard'),
    _global('importCard', '从旧版文件夹导入', 'data', 'backup', link_id='DataGroup.importCard'),
    _global('diagnosticCard', '导出排查包', 'data', 'diagnostics', link_id='DataGroup.diagnosticCard'),

    # 关于
    _global('aboutCard', '关于', 'about', 'header'),
    _global('aboutCard.homeButton', '项目主页', 'about', 'header', link_id='githubCard'),
    _global('agentPromptCard', 'AI 助手', 'about', 'project'),
    _global('bilibiliCard', '哔哩哔哩', 'about', 'project'),
    _global('qqGroupCard', 'QQ群', 'about', 'project'),
    _global('updateSourceCard', '更新源', 'update', 'source', ('update_source', 'update_prerelease_enable'), doc='doc:Tutorial#更新'),
    _global('checkUpdateCard', '启动时检测更新', 'update', 'source', ('check_update',)),
    _global('updateFullEnableCard', '更新时下载完整包', 'update', 'source', ('update_full_enable',)),
    _global('updateDownloadProxyCard', '下载代理', 'update', 'source', ('update_download_proxy',)),
    _global('githubTokenCard', 'GitHub Token', 'update', 'source', ('github_token',),
        secret_keys=('github_token',)),
    _global('mirrorchyanCdkCard', 'Mirror 酱 CDK', 'update', 'source', ('mirrorchyan_cdk',),
        secret_keys=('mirrorchyan_cdk',)),
    _global('languageCard', '界面语言 / 界面語言 / 日本語 / 인터페이스 언어 / UI Language', 'appearance', 'appearance', ('ui_language',)),
    _global('telemetryCard', '匿名使用数据收集', 'advanced', 'privacy', ('telemetry_enable',)),
)

_BY_ID = {setting.id: setting for setting in SETTINGS}
_BY_KEY = {key: setting for setting in SETTINGS for key in setting.keys}


def find_setting(key: str) -> Setting | None:
    return _BY_ID.get(key) or _BY_KEY.get(key)
