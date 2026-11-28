"""Check desktop navigation mentioned in the maintained Markdown documents."""
import gettext
import re
from pathlib import Path

import pytest
from opencc import OpenCC

from module.docs.paths import EXTERNAL, HISTORICAL, breadcrumbs, desktop_paths
from module.settings_registry import find_setting


ROOT = Path(__file__).resolve().parents[2]
LINK = re.compile(r'\bsetting:([^\s)`<>"\]\'，。]*)')


@pytest.mark.parametrize("text, expected", [
    ("在「设置 › 运行方式 > 本地操作模式」打开", [("设置", "运行方式", "本地操作模式")]),
    ("`設定 → 高級`、`设置` → `关于` → `AI 助手`", [("設定", "高級"), ("设置", "关于", "AI 助手")]),
    ("「任务 → 货币战争 → 启用「货币战争」积分奖励」", [("任务", "货币战争", "启用「货币战争」积分奖励")]),
    ("例如通过设置 › 消息推送 › 启用 Go-cqhttp 通知。", [("设置", "消息推送", "启用 Go-cqhttp 通知")]),
    ("（运行→定时任务）", [("运行", "定时任务")]),
])
def test_breadcrumbs_read_the_whole_path(text, expected):
    assert list(breadcrumbs(text)) == expected


@pytest.mark.parametrize("language", ["zh_TW", "en_US", "ja_JP", "ko_KR"])
def test_every_setting_path_label_has_a_translation(language, compiled_locales):
    catalog = gettext.translation("march7th", compiled_locales, languages=[language])
    labels = {label for path in desktop_paths() for label in path}
    assert not labels.difference(catalog._catalog)
