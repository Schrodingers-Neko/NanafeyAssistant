"""Actions on the help card; logs_dir follows the active desktop data layout."""
from dataclasses import dataclass
from pathlib import Path

from utils import brand
from utils.paths import logs_dir


@dataclass(frozen=True, slots=True)
class SupportActions:
    faq: str
    issues_url: str
    log_folder: Path


def support_actions():
    return SupportActions("doc:FAQ", brand.ISSUES_URL, Path(logs_dir()))
