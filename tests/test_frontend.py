"""前端静态一致性测试：无需浏览器，检查语法、DOM 引用、主题与资源。"""

import re
import shutil
import subprocess
import unittest
from pathlib import Path

from mdflow.config import THEMES, TRANSLATE_PROVIDERS, LLM_PRESETS

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "mdflow" / "web"


class FrontendStaticTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = (WEB / "index.html").read_text(encoding="utf-8")
        cls.js = (WEB / "app.js").read_text(encoding="utf-8")
        cls.css = (WEB / "style.css").read_text(encoding="utf-8")
        cls.themes = (WEB / "themes.css").read_text(encoding="utf-8")

    def test_js_syntax_with_node(self):
        if not shutil.which("node"):
            self.skipTest("未安装 Node.js，跳过 JS 语法检查")
        r = subprocess.run(["node", "--check", str(WEB / "app.js")],
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_static_files_exist(self):
        for f in ["index.html", "app.js", "style.css", "themes.css"]:
            self.assertTrue((WEB / f).is_file(), f)
            self.assertGreater((WEB / f).stat().st_size, 1000, f)

    def test_html_ids_unique(self):
        ids = re.findall(r'\bid="([^"]+)"', self.html)
        self.assertEqual(len(ids), len(set(ids)), "index.html 存在重复 id")

    def test_js_dom_references_resolve(self):
        """app.js 里所有 $('#id') 引用，必须能在 HTML 或动态模板里找到。"""
        refs = set(re.findall(r'\$\("#([A-Za-z0-9_-]+)"\)', self.js))
        declared = set(re.findall(r'\bid="([^"]+)"', self.html)) | \
            set(re.findall(r'\bid="([^"]+)"', self.js)) | \
            set(re.findall(r'data-[a-z]+="([^"]+)"', self.js))
        # 动态 id（树分组）用随机生成，不在静态引用里
        missing = sorted(r for r in refs if r not in declared)
        self.assertEqual(missing, [], f"这些 DOM id 在页面/模板里找不到：{missing}")

    def test_themes_match_config(self):
        ids = set(re.findall(r'html\[data-theme="([a-z-]+)"\]', self.themes))
        cfg_ids = {t["id"] for t in THEMES}
        self.assertEqual(cfg_ids - ids, set(), "themes.css 缺少这些主题")
        self.assertEqual(len(THEMES), 14)

    def test_css_uses_variables(self):
        for var in ["--bg", "--fg", "--accent", "--border", "--code-bg"]:
            self.assertIn(var, self.css + self.themes)

    def test_html_references_existing_stylesheets_and_js(self):
        for f in ["style.css", "themes.css", "app.js"]:
            self.assertIn(f, self.html)

    def test_render_libs_declared(self):
        for lib in ["marked", "DOMPurify", "hljs", "katex", "renderMathInElement", "mermaid"]:
            self.assertIn(lib, self.js)
        for lang in ["cpp", "rust", "go", "python", "json", "yaml", "xml",
                     "typescript", "csharp", "java", "php"]:
            # 语言支持由 hljs 提供；这里确认示例笔记覆盖了主流语言
            examples = "\n".join(p.read_text(encoding="utf-8")
                                 for p in (ROOT / "examples").rglob("*.md"))
            self.assertIn("```" + lang, examples, f"示例笔记缺少 {lang} 代码块")

    def test_provider_catalog_consistency(self):
        ids = {p["id"] for p in TRANSLATE_PROVIDERS}
        self.assertTrue({"mymemory", "google", "libretranslate", "lingva", "custom",
                         "baidu", "youdao", "caiyun", "deepl", "azure"} <= ids)
        self.assertEqual(len(ids), len(TRANSLATE_PROVIDERS))
        self.assertTrue(any(p["id"] == "ollama" for p in LLM_PRESETS))
        self.assertTrue(any(p["id"] == "custom" for p in LLM_PRESETS))
        self.assertTrue({"hunyuan", "qianfan", "ark", "siliconflow", "qwen"}
                        <= {p["id"] for p in LLM_PRESETS})

    def test_language_selects_replace_free_text_inputs(self):
        self.assertIn('<select id="svc-source">', self.js)
        self.assertIn('<select id="svc-target">', self.js)
        self.assertIn('<select id="set-t-source">', self.js)
        self.assertIn('<select id="set-t-target">', self.js)
        self.assertIn("function langOptions(", self.js)
        self.assertNotIn('id="svc-source" value=', self.js)
        self.assertNotIn('id="svc-target" value=', self.js)

    def test_proxy_settings_fields(self):
        for kw in ["set-proxy-on", "set-proxy-host", "set-proxy-port",
                   '127.0.0.1', '7890', "network: { proxy:"]:
            self.assertIn(kw, self.js, kw)
        self.assertIn("Ollama", self.js)
        self.assertIn("直连", self.js)

    def test_llm_profile_dropdown_marks_cloud_services(self):
        self.assertIn("需 Key", self.js)
        self.assertIn("need_key", self.js)
        self.assertIn("阿里云百炼", self.js)

    def test_code_block_fold_wiring(self):
        self.assertIn("function setupCodeFolds(", self.js)
        self.assertIn("function syncCodeFold(", self.js)
        self.assertIn('data-code-fold', self.js)
        self.assertIn('$("#preview").addEventListener("click"', self.js)
        self.assertIn("collapsedCode", self.js)
        css = (WEB / "style.css").read_text(encoding="utf-8")
        self.assertIn(".code-fold-btn", css)
        self.assertIn(".code-block.collapsed > pre", css)
        self.assertIn("[hidden]", css)

    def test_html_forms_and_safety_defaults(self):
        self.assertIn("allow_html_forms", self.js)
        self.assertIn("allow_inline_script", self.js)
        self.assertIn("DOMPurify", self.js)

    def test_strict_offline_never_falls_back_to_cdn(self):
        self.assertIn('source === "local" ? [lib.local]', self.js)
        self.assertIn("mermaid.min.js", self.js)
        self.assertIn('source !== "local"', self.js)
        self.assertIn('$(s).onerror = null', self.js)

    def test_preview_replace_guards_duplicate_selection(self):
        self.assertIn("lastIndexOf", self.js)
        self.assertIn("出现多次", self.js)

    def test_translate_dialog_has_scope_selector(self):
        self.assertEqual(self.js.count('id="svc-scope"'), 2)  # AI 与翻译各一个
        self.assertIn("处理范围", self.js)
        self.assertIn("没有选中文字时会自动用整篇笔记", self.js)

    def test_delete_current_clears_ui_state(self):
        seg = self.js[self.js.index("async function deleteCurrent"):
                      self.js.index("预览渲染 -- */")]
        for kw in ["#toc", "#editor", "mdflow.last", "state.dirty = false", "save-state"]:
            self.assertIn(kw, seg, kw)

    def test_hidden_attribute_overrides_component_display(self):
        """回归：.modal-backdrop/.welcome/.editor-wrap 都设了 display，曾让 hidden 失效。"""
        css = (WEB / "style.css").read_text(encoding="utf-8")
        self.assertRegex(css, r"\[hidden\]\s*\{\s*display:\s*none\s*!important\s*;?\s*\}")
        self.assertLess(css.index("[hidden] {"), css.index(".modal-backdrop {"))

    def test_modal_close_has_fallback_binding(self):
        seg = self.js[self.js.index("function bindEvents"):
                      self.js.index("async function init")]
        self.assertIn('$("#modal-close").onclick = closeModal', seg)

    def test_escape_closes_visible_modal_without_state(self):
        self.assertIn('getComputedStyle(bd).display !== "none"', self.js)
        self.assertIn("if (modalVisible || state.modal) closeModal()", self.js)

    def test_shortcut_catalog_is_single_source(self):
        self.assertIn("const SHORTCUTS = [", self.js)
        self.assertIn("function shortcutTableHtml()", self.js)
        self.assertIn("function shortcutHelpDialog()", self.js)
        self.assertIn("${shortcutTableHtml()}", self.js)   # 设置关于页复用
        self.assertIn('$("#set-help").onclick = shortcutHelpDialog', self.js)
        for key in ["Ctrl + S", "Ctrl + E", "Ctrl + K", "Ctrl + ,", "F1 / Ctrl + /",
                    "Ctrl + B", "Ctrl + I", "Ctrl + Shift + K", "Ctrl + Enter"]:
            self.assertIn(key, self.js, key)
        self.assertGreaterEqual(self.js.count('["Ctrl + '), 9)

    def test_shortcut_handlers_and_guards(self):
        for kw in ["e.key === \"F1\"", 'e.code === "Slash"',
                   'ctrl && k === ","', 'e.altKey && k === "n"',
                   'e.altKey && k === "i"', "if (modalVisible) return",
                   "if (typing && !inEditor", "function editWrap(",
                   "function editLinePrefix(", "function editLink(",
                   'e.key === "Enter"']:
            self.assertIn(kw, self.js, kw)
        css = (WEB / "style.css").read_text(encoding="utf-8")
        self.assertIn(".shortcut-grid", css)
        self.assertIn(".shortcut-grid kbd", css)

    def test_browser_reserved_keys_not_hijacked(self):
        """Ctrl+T / Ctrl+N / Ctrl+L / Ctrl+W 等浏览器保留键不抢占。"""
        for bad in ['k === "t"', 'k === "l"', 'k === "w"', 'ctrl && k === "n"']:
            self.assertNotIn(bad, self.js, bad)

    def test_modal_placeholder_title_is_empty(self):
        self.assertIn('<h2 id="modal-title"></h2>', self.html)


if __name__ == "__main__":
    unittest.main()
