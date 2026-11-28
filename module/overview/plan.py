"""完整运行的编排顺序与准入条件。每组仍在原先构造步骤列表的时刻求值。

Nanafey Assistant: the HSR steps inherited from March7thAssistant were removed. Nexus Anima steps are
added here (STEP_NAMES, STEPS and the order tuples) when automation tasks are written (milestone M7).
"""
from dataclasses import dataclass
import sys

from utils.date import Date


@dataclass(frozen=True)
class Step:
    icon: str
    setting: str
    switches: tuple[str, ...] = ()
    timestamp: str = ""
    cycle: str = ""


STEP_NAMES: dict[str, str] = {}

STEPS: dict[str, Step] = {}
PREPARATION: tuple[str, ...] = ()
TOUCH: tuple[str, ...] = ()


def main_order(cfg):
    return ()


def plan_order(cfg, touch=False):
    return TOUCH if touch else PREPARATION + main_order(cfg)


def planned_steps(cfg, task, *, touch, backend):
    order = TOUCH if touch else PREPARATION if task == "routine" else plan_order(cfg, touch)
    return [key for key in order if entry_state(key, cfg, touch=touch, full_run=task != "routine") == "pending"
            and detail_state(key, cfg, backend=backend, headless=lambda: False)
            in ("pending", "claim_only")]


def due(cycle, timestamp, hour, now=None):
    check = {"day": Date.is_next_x_am, "week": Date.is_next_mon_x_am, "month": Date.is_next_month_x_am}[cycle]
    return check(timestamp, hour) if now is None else check(timestamp, hour, now=now)


def cycle_for(step, cfg):
    return step.cycle


def entry_state(key, cfg, *, touch=False, full_run=True, now=None):
    """是否将该函数加入 run_steps。内层自行跳过的操作仍进入原有日志和恢复流程。"""
    step = STEPS[key]
    if not all(getattr(cfg, switch) for switch in step.switches):
        return "disabled"
    if step.timestamp and full_run:
        cycle = cycle_for(step, cfg)
        if not due(cycle, getattr(cfg, step.timestamp), cfg.refresh_hour, now):
            return "done_" + cycle
    return "pending"


def desktop_extra_supported(backend, is_headless):
    return sys.platform == "win32" and (backend() != "cloud" or not is_headless())


def detail_state(key, cfg, *, now=None, backend="local", headless=lambda: False):
    """已进入步骤后，游戏操作前已有的跳过条件。实时画面才能决定的内容留待运行确认。"""
    return "pending"


def select_steps(order, cfg, actions, *, full_run=True, touch=False, only=None):
    from utils.runs import observe_step

    steps = []
    for key in order:
        if only and key != only:
            continue
        if entry_state(key, cfg, full_run=full_run, touch=touch) == "pending":
            action = actions[key]

            def skipped(key=key):
                if not full_run:
                    return False
                from module.config.platform import get_control_backend
                state = detail_state(key, cfg, backend=get_control_backend(cfg),
                                     headless=lambda: False)
                return state not in ("pending", "claim_only")

            steps.append((STEP_NAMES[key], observe_step(key, action, skipped)))
    return steps
