"""真实浏览器 UI 回归测试（可选依赖 playwright）。

复现并锁死用户反馈的问题：启动后冒出一个「标题」空框，ESC / 点 X 都关不掉。
根因是 .modal-backdrop{display:grid} 压过了 HTML 的 hidden 属性，同时初始状态下
右上角 X 没有任何事件绑定。这里用真实 Chromium 验证修复，并顺带验证
.welcome / .editor-wrap 的 hidden 语义（打开笔记后欢迎页必须消失）。

没有 playwright 或浏览器不可用会自动跳过，不影响 `unittest discover` 全绿。
"""

import os
import re
import tempfile
import threading
import unittest
from pathlib import Path

from mdflow.app import make_server
from mdflow.config import Config
from mdflow.vault import Vault

try:
    from playwright.sync_api import sync_playwright
    HAS_PLAYWRIGHT = True
except ImportError:  # pragma: no cover
    HAS_PLAYWRIGHT = False

ROOT = Path(__file__).resolve().parent.parent
NOTE = "测试/浏览器验收.md"

SNAP = """() => ({
  modal: getComputedStyle(document.querySelector('#modal-backdrop')).display,
  editor: getComputedStyle(document.querySelector('#editor-wrap')).display,
  preview: getComputedStyle(document.querySelector('#preview')).display,
  welcome: getComputedStyle(document.querySelector('#welcome')).display,
  modalHidden: document.querySelector('#modal-backdrop').hidden,
  title: document.querySelector('#modal-title').textContent
})"""


@unittest.skipUnless(HAS_PLAYWRIGHT, "需要可选依赖 playwright")
class BrowserUITest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        base = Path(cls.tmp.name)
        cls.cfg = Config(base / "config.json")
        cls.cfg.data["vault"] = str(base / "data")
        # 严格离线：避免测试去连 CDN，顺便验证 source=local 不回退
        cls.cfg.data["render"]["source"] = "local"
        cls.cfg.save()
        cls.vault = Vault(cls.cfg.vault_path(),
                          ignore_dirs=cls.cfg.data["import"]["ignore_dirs"],
                          extensions=cls.cfg.data["import"]["extensions"])
        cls.vault.write_note(NOTE, (
            "# 浏览器验收\n\n这是一段正文。\n\n"
            "```python\nprint('hello')\nprint('world')\n```\n\n"
            "```js\nconst x = 1;\n```\n"))
        cls.srv = make_server("127.0.0.1", 0, cls.cfg, cls.vault)
        cls.url = f"http://127.0.0.1:{cls.srv.server_address[1]}/"
        cls.th = threading.Thread(target=cls.srv.serve_forever,
                                  kwargs={"poll_interval": 0.1}, daemon=True)
        cls.th.start()

        exe = os.environ.get("MDFLOW_CHROME")
        if not exe:
            for c in ("/usr/local/bin/chromium", "/usr/bin/google-chrome",
                      "/usr/bin/chromium", "/usr/bin/chromium-browser"):
                if Path(c).exists():
                    exe = c
                    break
        kw = {"headless": True, "args": ["--no-sandbox", "--disable-dev-shm-usage"]}
        if exe:
            kw["executable_path"] = exe
        try:
            cls.pw = sync_playwright().start()
            cls.browser = cls.pw.chromium.launch(**kw)
        except Exception as exc:  # pragma: no cover - 环境差异
            raise unittest.SkipTest(f"Chromium 不可用：{exc}") from exc

    @classmethod
    def tearDownClass(cls):
        if getattr(cls, "browser", None):
            cls.browser.close()
        if getattr(cls, "pw", None):
            cls.pw.stop()
        cls.srv.shutdown()
        cls.srv.server_close()
        cls.tmp.cleanup()

    # 沙盒无外网且严格离线，CDN 上的 marked 拿不到；注入一个只覆盖
    # 「标题 / 段落 / 围栏代码块」的极简渲染器，用来验证我们自己的 DOM 增强逻辑。
    # 真实 marked 的排版效果仍由本机联网验收，见 TEST_REPORT.md。
    MINI_MARKED = """
    (() => {
      const esc = (s) => String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
      window.marked = { parse: (md) => {
        const parts = String(md).split(/```/);
        let out = '';
        parts.forEach((part, i) => {
          if (i % 2 === 1) {
            const nl = part.indexOf('\\n');
            const lang = nl >= 0 ? part.slice(0, nl).trim() : '';
            const code = nl >= 0 ? part.slice(nl + 1) : part;
            out += '<pre><code class="language-' + esc(lang) + '">' + esc(code) + '</code></pre>';
          } else {
            part.split(/\\n+/).filter(Boolean).forEach((line) => {
              const m = line.match(/^(#{1,4})\\s+(.*)$/);
              out += m ? '<h' + m[1].length + '>' + esc(m[2]) + '</h' + m[1].length + '>'
                       : '<p>' + esc(line) + '</p>';
            });
          }
        });
        return out;
      }};
    })();
    """

    def setUp(self):
        self.page = self.browser.new_page(viewport={"width": 1400, "height": 900})
        self.page.add_init_script(self.MINI_MARKED)
        self.page.route(re.compile(r"cdn\.jsdelivr\.net"), lambda r: r.abort())
        self.page.goto(self.url, wait_until="domcontentloaded")
        self.page.wait_for_timeout(500)

    def tearDown(self):
        self.page.close()

    def snap(self):
        return self.page.evaluate(SNAP)

    def show_ghost(self):
        """模拟「没有走 openModal、state.modal 为 null」的异常弹窗（用户截图场景）。"""
        self.page.evaluate(
            "() => { document.querySelector('#modal-backdrop').hidden = false; }")

    # ------------------------------------------------------------ 初始态 --
    def test_01_no_ghost_modal_on_startup(self):
        s = self.snap()
        self.assertEqual(s["modal"], "none", "启动时不该出现空弹窗")
        self.assertTrue(s["modalHidden"])
        self.assertEqual(s["editor"], "none", "启动时不该显示编辑器占位符")
        self.assertEqual(s["welcome"], "grid", "欢迎页应正常显示")
        self.assertEqual(s["title"], "", "默认占位标题应为空")

    def test_02_esc_closes_ghost_modal(self):
        self.show_ghost()
        self.assertEqual(self.snap()["modal"], "grid")
        self.page.keyboard.press("Escape")
        self.page.wait_for_timeout(120)
        self.assertEqual(self.snap()["modal"], "none", "ESC 应关闭异常弹窗")

    def test_03_close_button_closes_ghost_modal(self):
        self.show_ghost()
        self.page.locator("#modal-close").click()
        self.page.wait_for_timeout(120)
        self.assertEqual(self.snap()["modal"], "none", "右上角 X 应关闭异常弹窗")

    def test_04_backdrop_click_closes_ghost_modal(self):
        self.show_ghost()
        self.page.locator("#modal-backdrop").click(position={"x": 5, "y": 5})
        self.page.wait_for_timeout(120)
        self.assertEqual(self.snap()["modal"], "none", "点遮罩空白处应关闭弹窗")

    # ---------------------------------------------------------- 正常弹窗 --
    def test_05_settings_opens_and_esc_closes(self):
        self.page.locator("#btn-settings").click()
        self.page.wait_for_timeout(200)
        s = self.snap()
        self.assertEqual(s["modal"], "grid")
        self.assertEqual(s["title"], "设置")
        self.page.keyboard.press("Escape")
        self.page.wait_for_timeout(150)
        self.assertEqual(self.snap()["modal"], "none")

    def test_06_import_opens_and_x_closes(self):
        self.page.locator("#btn-import").click()
        self.page.wait_for_timeout(200)
        self.assertEqual(self.snap()["title"], "导入笔记")
        self.page.locator("#modal-close").click()
        self.page.wait_for_timeout(150)
        self.assertEqual(self.snap()["modal"], "none")

    # ------------------------------------------------- 打开笔记后的显隐 --
    def test_07_open_note_hides_welcome_and_shows_preview(self):
        self.open_note()
        s = self.snap()
        self.assertEqual(s["welcome"], "none", "打开笔记后欢迎页必须消失")
        self.assertEqual(s["editor"], "none", "默认应是预览模式")
        self.assertNotEqual(s["preview"], "none", "预览区应显示")

    def test_08_edit_mode_toggles_editor_and_preview(self):
        self.open_note()
        self.page.locator("#mode-edit").click()
        self.page.wait_for_timeout(150)
        s = self.snap()
        self.assertEqual(s["editor"], "flex", "编辑模式应显示源码编辑器")
        self.assertEqual(s["preview"], "none")
        self.assertEqual(s["welcome"], "none")
        self.page.locator("#mode-preview").click()
        self.page.wait_for_timeout(150)
        s = self.snap()
        self.assertEqual(s["editor"], "none")
        self.assertNotEqual(s["preview"], "none")

    def open_note(self):
        self.page.wait_for_selector(f'[data-path="{NOTE}"]', timeout=10000)
        self.page.evaluate("""() => {
            const b = document.querySelector('[data-path="%s"]');
            if (b) b.click();
        }""" % NOTE)
        # openNote 是异步的：等预览 DOM 真正生成，避免高负载下点太快落到空 state.current
        self.page.wait_for_function(
            "() => { const p = document.querySelector('#preview');"
            " return p && !p.hidden && !!p.querySelector('.doc-inner'); }",
            timeout=10000)
        self.page.wait_for_timeout(120)

    # ------------------------------------------------------- 代码块折叠 --
    def test_09_code_block_can_fold_and_expand(self):
        self.open_note()
        blocks = self.page.locator("#preview .code-block")
        self.assertGreaterEqual(blocks.count(), 2, "渲染后每个代码块应各有折叠容器")
        first = blocks.first
        self.assertEqual(first.locator("pre").evaluate(
            "e => getComputedStyle(e).display") != "none", True)
        first.locator(".code-fold-btn").click()
        self.page.wait_for_timeout(120)
        self.assertTrue("collapsed" in first.get_attribute("class"))
        self.assertEqual(first.locator("pre").evaluate(
            "e => getComputedStyle(e).display"), "none", "折叠后代码块应隐藏")
        self.assertEqual(first.locator(".code-fold-hint").evaluate(
            "e => getComputedStyle(e).display"), "block")
        self.assertIn("已折叠", first.locator(".code-fold-hint").inner_text())
        first.locator(".code-fold-btn").click()
        self.page.wait_for_timeout(120)
        self.assertNotIn("collapsed", first.get_attribute("class"))
        self.assertNotEqual(first.locator("pre").evaluate(
            "e => getComputedStyle(e).display"), "none")

    def test_10_fold_state_survives_re_render(self):
        """切换主题会重渲染预览，折叠状态不能丢。"""
        self.open_note()
        first = self.page.locator("#preview .code-block").first
        first.locator(".code-fold-btn").click()
        self.assertTrue("collapsed" in first.get_attribute("class"))
        self.page.locator("#theme-select").select_option("nord")
        self.page.wait_for_timeout(600)
        first = self.page.locator("#preview .code-block").first
        self.assertTrue("collapsed" in first.get_attribute("class"))
        self.assertEqual(first.locator("pre").evaluate(
            "e => getComputedStyle(e).display"), "none")
        self.page.locator("#theme-select").select_option("xuanzhi")

    # ------------------------------------------------ 语言下拉 / 设置项 --
    def test_11_translate_dialog_languages_are_selects(self):
        self.open_note()
        self.page.locator("#btn-translate").click()
        self.page.wait_for_selector("#svc-source", timeout=10000)
        for sel in ("#svc-source", "#svc-target"):
            self.assertEqual(self.page.locator(sel).evaluate("e => e.tagName"), "SELECT")
        self.assertGreater(self.page.locator("#svc-target option").count(), 15)
        self.assertIn("自动检测", self.page.locator("#svc-source").inner_text())
        self.assertNotIn("自动检测", self.page.locator("#svc-target").inner_text(),
                         "目标语言不该出现 auto")
        self.page.locator("#svc-target").select_option("ja")
        self.assertEqual(self.page.locator("#svc-target").input_value(), "ja")
        self.page.keyboard.press("Escape")
        self.page.wait_for_timeout(150)

    def test_12_settings_have_proxy_and_domestic_llm_profiles(self):
        self.page.locator("#btn-settings").click()
        self.page.wait_for_selector("#set-proxy-host", timeout=10000)
        self.assertEqual(self.page.locator("#set-proxy-host").input_value(), "127.0.0.1")
        self.assertEqual(self.page.locator("#set-proxy-port").input_value(), "7890")
        self.assertFalse(self.page.locator("#set-proxy-on").is_checked())
        self.assertEqual(self.page.locator("#set-t-source").evaluate("e => e.tagName"), "SELECT")
        self.assertEqual(self.page.locator("#set-t-target").evaluate("e => e.tagName"), "SELECT")
        self.page.locator('#set-tabs .tab[data-p="llm"]').click()
        opts = self.page.locator("#set-l-profile option")
        self.assertGreaterEqual(opts.count(), 10, "LLM 配置下拉不应只有 Ollama")
        self.assertIn("腾讯混元", self.page.locator("#set-l-profile").inner_text())
        self.assertIn("百度千帆", self.page.locator("#set-l-profile").inner_text())
        self.page.keyboard.press("Escape")
        self.page.wait_for_timeout(150)

    # ------------------------------------------------------------ 快捷键 --
    def enter_edit(self):
        self.open_note()
        self.page.locator("#mode-edit").click()
        self.page.wait_for_timeout(120)

    def select_text(self, needle):
        return self.page.evaluate("""(needle) => {
            const ta = document.querySelector('#editor');
            const i = ta.value.indexOf(needle);
            if (i < 0) throw new Error('编辑器里找不到：' + needle);
            ta.focus();
            ta.setSelectionRange(i, i + needle.length);
        }""", needle)

    def editor_value(self):
        return self.page.locator("#editor").input_value()

    def test_13_f1_opens_shortcut_help(self):
        self.page.keyboard.press("F1")
        self.page.wait_for_timeout(200)
        self.assertEqual(self.page.locator("#modal-title").inner_text(), "快捷键")
        body = self.page.locator("#modal-body").inner_text()
        for kw in ["Ctrl + S", "Ctrl + B", "F1 / Ctrl + /", "源码编辑模式", "预览阅读"]:
            self.assertIn(kw, body, kw)
        self.assertGreater(self.page.locator(".shortcut-grid kbd").count(), 15)
        self.page.keyboard.press("Escape")
        self.page.wait_for_timeout(150)
        self.assertEqual(self.page.locator("#modal-backdrop").evaluate(
            "e => getComputedStyle(e).display"), "none")

    def test_14_ctrl_slash_opens_help_even_when_modal_is_open(self):
        self.page.locator("#btn-settings").click()
        self.page.wait_for_selector("#set-proxy-host", timeout=10000)
        self.page.keyboard.press("Control+/")
        self.page.wait_for_timeout(200)
        self.assertEqual(self.page.locator("#modal-title").inner_text(), "快捷键")
        self.page.keyboard.press("Escape")

    def test_15_ctrl_comma_opens_settings(self):
        self.page.keyboard.press("Control+,")
        self.page.wait_for_timeout(200)
        self.assertEqual(self.page.locator("#modal-title").inner_text(), "设置")
        self.page.keyboard.press("Escape")

    def test_16_editor_wrap_shortcuts(self):
        self.enter_edit()
        for keys, expected in [
            ("Control+b", "**这是一段正文。**"),
            ("Control+i", "*这是一段正文。*"),
            ("Control+`", "`这是一段正文。`"),
        ]:
            # 每次先把内容复位，避免上一步的包裹符参与下一次选区
            self.page.evaluate("""() => {
                const ta = document.querySelector('#editor');
                ta.value = ta.value.replace(/\\*{1,2}|`/g, '');
            }""")
            self.select_text("这是一段正文。")
            self.page.keyboard.press(keys)
            self.assertIn(expected, self.editor_value(), keys)

    def test_17_editor_line_and_link_shortcuts(self):
        self.enter_edit()
        self.select_text("这是一段正文。")
        self.page.keyboard.press("Control+Shift+8")
        self.assertIn("- 这是一段正文。", self.editor_value())
        self.page.keyboard.press("Control+Shift+8")   # 再按一次取消
        self.assertNotIn("- 这是一段正文。", self.editor_value())

        self.select_text("这是一段正文。")
        self.page.keyboard.press("Control+Shift+7")
        self.assertIn("1. 这是一段正文。", self.editor_value())
        self.page.keyboard.press("Control+Shift+7")

        self.select_text("这是一段正文。")
        self.page.keyboard.press("Control+Shift+9")
        self.assertIn("> 这是一段正文。", self.editor_value())
        self.page.keyboard.press("Control+Shift+9")

        self.select_text("这是一段正文。")
        self.page.keyboard.press("Control+Shift+K")
        self.assertIn("[这是一段正文。](https://)", self.editor_value())

    def test_18_ctrl_enter_saves_and_returns_to_preview(self):
        self.enter_edit()
        self.page.evaluate("""() => {
            const ta = document.querySelector('#editor');
            ta.value = ta.value + '\\n\\n快捷键验收标记。';
        }""")
        self.page.locator("#editor").click()
        self.page.keyboard.press("Control+Enter")
        self.page.wait_for_function(
            "() => document.querySelector('#editor-wrap').hidden === true", timeout=10000)
        s = self.snap()
        self.assertNotEqual(s["preview"], "none", "保存后应回到预览")
        self.assertEqual(s["editor"], "none")
        # 内容确实落盘，而不是只改了内存
        from mdflow.vault import Vault
        v = Vault(self.cfg.vault_path())
        self.assertIn("快捷键验收标记。", v.read_note(NOTE)["content"])

    def test_19_tab_indents_in_editor(self):
        self.enter_edit()
        self.page.evaluate("""() => {
            const ta = document.querySelector('#editor');
            ta.value = 'abc';
            ta.focus(); ta.setSelectionRange(0, 0);
        }""")
        self.page.keyboard.press("Tab")
        self.assertTrue(self.editor_value().startswith("  abc"))


if __name__ == "__main__":
    unittest.main()
