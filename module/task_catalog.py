"""Task-page metadata and calculations. All labels stored here are source msgids."""
from dataclasses import dataclass

from module.content_pages import PAGE_BY_ID
from module.localization import tr
from module.overview import plan
from module.settings_registry import SETTINGS, Scope, find_setting


@dataclass(frozen=True)
class Task:
    id: str
    description: str
    switches: tuple[str, ...]
    action: str
    steps: tuple[str, ...]
    menu: tuple[tuple[str, str], ...] = ()
    presets: tuple[tuple[str, str], ...] = ()
    touch: bool = False

    @property
    def page(self):
        return PAGE_BY_ID[self.id]

    @property
    def name(self):
        return self.page.name

    @property
    def group(self):
        return self.page.task_group

    @property
    def icon(self):
        return self.page.icon


# Nanafey Assistant: the HSR task pages inherited from March7thAssistant were removed. Nexus Anima task
# pages are added here when automation tasks are written (milestone M7).
TASK_MENUS: dict[str, dict[str, str]] = {}


TASKS: tuple[Task, ...] = ()
BY_ID = {task.id: task for task in TASKS}
# Only operations without an existing one-shot CLI action use a scoped routine.
PAGE_ACTIONS: tuple[str, ...] = ()


def step_page(step_id):
    return find_setting(plan.STEPS[step_id].setting).page


@dataclass(frozen=True)
class TaskStatus:
    kind: str
    text: str
    steps: tuple = ()
    progress: tuple = ()  # (STATE key, saved value)


def status(task, rows, config, *, supported=True):
    from module.overview.cards import STATUS_TEXT
    steps = tuple(row for row in (rows or ()) if row.id in task.steps)
    if not supported:
        kind = "unsupported"
    else:
        states = {row.status for row in steps}
        kind = next((s for s in ("running", "pending", "claim_only", "not_due", "zero_count",
                                 "done_day", "done_week", "done_month", "unsupported", "disabled")
                     if s in states), "unknown")
    progress = tuple((key, config.get_value(key)) for item in SETTINGS if item.page == task.id
                     for key in item.keys if item.key_scope(key) == Scope.STATE)
    return TaskStatus(kind, tr(STATUS_TEXT[kind]) if kind in STATUS_TEXT else tr("暂时无法读取"), steps, progress)


@dataclass(frozen=True)
class Estimate:
    text: str
    ratio: float


def estimate(task_id, config, now=None):
    """Resource estimate shown on a task card. No Nexus Anima task has one yet."""
    return None
