"""Manual task details run inside the existing exclusive routine process."""
from module.task_catalog import BY_ID


def run_page(page_id, config, *, touch=False):
    """Run one task page inside the routine process. Nexus Anima pages are added in milestone M7."""
    if page_id not in BY_ID:
        return False
    return False
