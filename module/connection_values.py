"""Normalize stored backend/profile choices without loading a configuration instance.

Nanafey Assistant only supports the local PC client, so both values default to it. A value written by hand
is returned as-is so the platform layer can report it as invalid.
"""


def configured_backend(config):
    value = getattr(config, "control_backend", None)
    return "local" if value is None else value


def configured_profile(config):
    profile = getattr(config, "ui_profile", None)
    return "pc_1080" if profile is None else profile
