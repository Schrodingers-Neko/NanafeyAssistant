"""Risks the user confirms once, before a feature first touches the game.

The first-launch disclaimer is a general notice. A feature that changes or operates the game also asks
for its own confirmation, at the moment the user first turns to it (app/tools/risk_consent.py shows the
dialog and holds its text). The answer is kept in the config, for every account.

Code that can run unattended (scheduled runs, the command line) only reads `accepted`: it never asks. A
feature that isn't confirmed yet is skipped with a log line, and the rest of the run goes on.

- "hnaunlocker": HNAUnlocker changes the running game (frame rate, field of view, 反虚化).
- Game automation (M7) adds its own entry here; see PLAN.md.
"""

KEYS = {
    "hnaunlocker": "hnaunlocker_risk_accepted",
}


def accepted(config, name) -> bool:
    return bool(config.get_value(KEYS[name], False))


def accept(config, name) -> None:
    config.set_value(KEYS[name], True)
