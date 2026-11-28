"""首次配置里可调整的完整运行开关、副本和耗时估算。"""
from dataclasses import dataclass

from module.localization import tr
from module.task_catalog import BY_ID

# Full-run tasks offered by the first-run setup. M7A's HSR tasks were removed; Nexus Anima tasks are added
# in milestone M7 together with their typical durations.
TASK_IDS: tuple[str, ...] = ()
WEEKLY: frozenset[str] = frozenset()
PRESETS = {"recommended": TASK_IDS, "daily": TASK_IDS, "all": TASK_IDS}
# 常见配置的下限、上限，单位为分钟。每次完整运行只计一次启动和收尾。
MINUTES = {"startup": (3, 5)}
# Stages the setup lets the user pick for spending stamina. Nexus Anima has none yet.
INSTANCE_TYPES: tuple[str, ...] = ()


@dataclass(frozen=True)
class SetupTask:
    id: str
    name: str
    description: str
    icon: str
    weekly: bool


@dataclass(frozen=True)
class InstanceItem:
    value: str
    text: str
    info: str


@dataclass(frozen=True)
class InstanceType:
    value: str
    text: str
    items: tuple[InstanceItem, ...]


def tasks(available):
    descriptions: dict[str, str] = {}
    return tuple(SetupTask(key, tr(BY_ID[key].name), descriptions.get(key, tr(BY_ID[key].description)),
                           BY_ID[key].icon, key in WEEKLY) for key in TASK_IDS if available(key))


def enabled_tasks(config, available):
    return frozenset(key for key in available if any(config.get_value(switch) for switch in BY_ID[key].switches))


def preset_tasks(preset, available):
    return frozenset(available).intersection(PRESETS.get(preset, ()))


def instances():
    return ()


def instance(config):
    return "", ""


def instance_note(config):
    return ""


def task_changes(config, available, enabled, selected, before_enabled, before_instance):
    enabled = set(enabled)
    values = {}
    for key in enabled.symmetric_difference(before_enabled).intersection(available):
        switches = BY_ID[key].switches
        on = key in enabled
        if any(bool(config.get_value(switch)) != on for switch in switches):
            values.update(dict.fromkeys(switches, on))
    return values


def _duration(low, high):
    low, high = (5 * ((n + 2) // 5) for n in (low, high))
    if low < 60 and high > 90:
        return tr("{minutes} 分钟–{hours} 小时").format(minutes=low, hours=f"{high / 60:.1f}".removesuffix(".0"))
    if high <= 90:
        return tr("{minutes} 分钟").format(minutes=str(low) if low == high else f"{low}–{high}")
    low, high = (f"{n / 60:.1f}".removesuffix(".0") for n in (low, high))
    return tr("{hours} 小时").format(hours=low if low == high else f"{low}–{high}")


def estimate(enabled):
    selected = set(enabled).intersection(TASK_IDS)
    if not selected:
        return tr("还没有选择任何任务，完整运行不会做任何事。")

    def duration(keys):
        return _duration(*(sum(MINUTES[key][i] for key in keys) for i in (0, 1)))

    daily = duration((selected - WEEKLY) | {"startup"})
    if weekly := selected & WEEKLY:
        return tr("按当前选择，每天大约 {daily}，周常每周另外 {weekly}（按常见配置估算）。").format(
            daily=daily, weekly=duration(weekly))
    return tr("按当前选择，每天大约 {daily}（按常见配置估算）。").format(daily=daily)
