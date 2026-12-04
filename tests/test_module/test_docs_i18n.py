# coding:utf-8
"""多语言文档（assets/docs/*.md）与统一加载函数测试。"""
import os

from module.localization.languages import get_lang_meta, localized_doc_path
from tools.i18n import DOC_BASES, check_docs


# 界面经 localized_doc_path 加载的文档，每个语言都应有独立版本
# 与工具链的 DOC_BASES 同源（曾各自维护，导致 Workflow 漏出后缀登记校验）
LOCALIZED_DOC_BASES = DOC_BASES
ALL_SUFFIXES = ("zh_TW", "ja_JP", "ko_KR", "en_US")



class TestDocBasesSingleSource:
    def test_doc_bases_complete(self):
        # 后缀登记校验 / 译文完整性校验 / zh_TW 生成 / 测试清单必须同源
        from tools.i18n import ZH_TW_DOC_BASES
        assert set(DOC_BASES) == {"Tutorial", "Workflow", "FAQ", "Background", "Changelog"}
        assert tuple(ZH_TW_DOC_BASES) == tuple(DOC_BASES)
        assert tuple(LOCALIZED_DOC_BASES) == tuple(DOC_BASES)

    def test_suffix_check_covers_workflow(self, tmp_path):
        # 回归：Workflow 曾不在后缀登记校验清单里，Workflow_xx.md 命名写错不会被告警
        (tmp_path / "Workflow_en.md").write_text("x", encoding="utf-8")
        (tmp_path / "Workflow_zh_TW.md").write_text("x", encoding="utf-8")
        warnings = check_docs(docs_dir=tmp_path)
        assert [w for w in warnings if "Workflow_en.md" in w and "后缀" in w], \
            "未注册后缀的 Workflow_en.md 应被告警"
        assert not [w for w in warnings if "Workflow_zh_TW.md" in w and "后缀" in w], \
            "已注册后缀的 Workflow_zh_TW.md 不应告警"


class TestLocalizedDocPath:
    def test_fallback_to_base(self, monkeypatch):
        monkeypatch.setattr("module.localization._current_lang", "zh_CN")
        assert localized_doc_path("不存在的文档") == "./assets/docs/不存在的文档.md"

    def test_missing_localized_falls_back(self, monkeypatch):
        monkeypatch.setattr("module.localization._current_lang", "ja_JP")
        # 没有 Tutorial_ja_JP 之外不存在的文档 → 回退基准
        assert localized_doc_path("不存在的文档") == "./assets/docs/不存在的文档.md"

    def test_localized_exists(self, monkeypatch):
        monkeypatch.setattr("module.localization._current_lang", "ja_JP")
        assert localized_doc_path("Tutorial") == "./assets/docs/Tutorial_ja_JP.md"

    def test_zh_tw_has_own_docs(self, monkeypatch):
        monkeypatch.setattr("module.localization._current_lang", "zh_TW")
        assert localized_doc_path("Tutorial") == "./assets/docs/Tutorial_zh_TW.md"

    def test_suffix_matches_registry(self):
        for code in ("zh_TW", "ja_JP", "ko_KR", "en_US"):
            assert get_lang_meta(code)["docs_suffix"] == code

    def test_all_loaded_docs_localized_for_every_language(self):
        """帮助侧栏列出的 6 篇文档，每种语言都要有独立版本（缺失会回退中文基准）。"""
        missing = []
        for base in LOCALIZED_DOC_BASES:
            for suffix in ALL_SUFFIXES:
                path = f"assets/docs/{base}_{suffix}.md"
                if not os.path.exists(path):
                    missing.append(path)
        assert missing == [], f"缺少本地化文档: {missing}"

    def test_reader_recognizes_translation_note_after_blank_lines(self, tmp_path):
        from module.docs.model import Callout
        from module.docs.reader import load_file

        manual = tmp_path / "Sample_en_US.md"
        manual.write_text("# Help\n\n\n\n> This document was translated from Simplified Chinese.\n\n"
                          "> Warning: Keep the backup.\n", encoding="utf-8")
        doc = load_file(manual, language="en_US")
        assert doc.title == "Help"
        assert [block.kind for block in doc.blocks if isinstance(block, Callout)] == ["declaration", "warning"]


class TestCheckDocs:
    def test_repo_state_has_no_doc_warning(self):
        """C1+C3 补齐文档后，仓库状态不应再有任何文档类警告。"""
        assert check_docs() == []

    def test_zh_tw_docs_are_up_to_date(self):
        """zh_TW 文档必须等于简体基准的转换结果（改了基准却忘记重新生成会失败）。"""
        from tools.i18n import generate_zh_tw_docs
        stale = [b for b, changed in generate_zh_tw_docs(write=False).items() if changed]
        assert stale == [], f"这些 zh_TW 文档落后于简体基准，运行 python -m tools.i18n docs-tw: {stale}"

    def test_zh_tw_doc_structure(self):
        """校验繁体文档生成器写出的标题、空行及转换声明。"""
        from tools.i18n import ZH_TW_DOC_BASES, ZH_TW_DOC_NO_NOTE, render_zh_tw_doc
        for base in ZH_TW_DOC_BASES:
            lines = render_zh_tw_doc(base).split("\n")
            assert lines[0].startswith("# "), f"{base}_zh_TW 首行应为 # 标题"
            if base in ZH_TW_DOC_NO_NOTE:
                continue
            assert lines[1].strip() == "", f"{base}_zh_TW 第 2 行应为空行"
            assert lines[2].startswith("> "), f"{base}_zh_TW 第 3 行应为声明"
            assert lines[3].strip() == "", f"{base}_zh_TW 声明后应为空行"


class TestReadme:
    def test_every_language_has_a_readme_with_its_own_language_bar(self):
        """每份 README 都存在，第 3 行是语言栏，加粗的是它自己。"""
        from tools.i18n import README_LANGS, readme_language_bar
        for file, _ in README_LANGS:
            lines = open(file, encoding="utf-8").read().split("\n")
            assert lines[0] == "# Nanafey Assistant", file
            assert lines[2] == readme_language_bar(file), f"{file} 第 3 行应为语言栏"

    def test_readme_tw_is_up_to_date(self):
        from tools.i18n import generate_zh_tw_readme
        assert not generate_zh_tw_readme(write=False), "README_TW.md 落后于 README.md，运行 python -m tools.i18n docs-tw"

    def test_readme_tw_marks_itself_and_says_it_was_converted(self, tmp_path):
        from tools.i18n import ZH_TW_README_NOTE, generate_zh_tw_readme, readme_language_bar
        (tmp_path / "README.md").write_text(f"# Nanafey Assistant\n\n{readme_language_bar('README.md')}\n\n"
                                            "简体说明，设置里的预览版和截图库，并为星布谷地签到。\n", encoding="utf-8")
        assert generate_zh_tw_readme(tmp_path)
        lines = (tmp_path / "README_TW.md").read_text(encoding="utf-8").split("\n")
        assert lines[2] == readme_language_bar("README_TW.md")
        assert lines[4] == ZH_TW_README_NOTE
        # OpenCC alone gives 截相簿, 併為 and 星布穀地; ZH_TW_FIXES puts the app's own words back.
        assert lines[6] == "簡體說明，設定裡的預覽版和截圖庫，並為星布谷地簽到。"
        assert not generate_zh_tw_readme(tmp_path)
