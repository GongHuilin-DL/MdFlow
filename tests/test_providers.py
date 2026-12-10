"""翻译 / LLM 适配层单元测试（外部网络全部 mock，不产生真实请求）。"""

import copy
import io
import json
import unittest
import urllib.error
from unittest.mock import patch

from mdflow.config import DEFAULTS
from mdflow import providers as P


class HelperTest(unittest.TestCase):
    def setUp(self):
        self.cfg = copy.deepcopy(DEFAULTS)

    def test_chunk_text_short(self):
        self.assertEqual(P.chunk_text("abc"), ["abc"])
        self.assertEqual(P.chunk_text(""), [])

    def test_chunk_text_long_preserves_content(self):
        text = "\n".join(f"段落{i}:" + "字" * 100 for i in range(12))
        chunks = P.chunk_text(text, 450)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(len(c) <= 450 for c in chunks))
        self.assertIn("段落0", chunks[0])
        self.assertIn("段落11", chunks[-1])

    def test_build_messages_has_system_and_user(self):
        msgs = P.build_messages("beautify", "# 标题\n正文")
        self.assertEqual(msgs[0]["role"], "system")
        self.assertIn("格式美化", msgs[0]["content"])
        self.assertEqual(msgs[1]["content"], "# 标题\n正文")

    def test_portable_prompt_covers_compatibility_rules(self):
        msgs = P.build_messages("portable", "x")
        s = msgs[0]["content"]
        for kw in ["mermaid", "$$", "flowchart", "GitHub", "VuePress", "语言"]:
            self.assertIn(kw, s)

    def test_custom_action_uses_instruction(self):
        msgs = P.build_messages("custom", "x", "改成 FAQ 格式")
        self.assertIn("改成 FAQ 格式", msgs[0]["content"])

    def test_clean_llm_output_removes_outer_fence(self):
        self.assertEqual(P._clean_llm_output("```markdown\n# A\n```\n"), "# A")
        self.assertEqual(P._clean_llm_output("plain text"), "plain text")

    def test_provider_catalog(self):
        cat = P.provider_catalog()
        self.assertTrue(any(p["id"] == "mymemory" for p in cat["translate"]))
        self.assertTrue(any(a["id"] == "portable" for a in cat["actions"]))


class TranslateTest(unittest.TestCase):
    def setUp(self):
        self.cfg = copy.deepcopy(DEFAULTS)

    def test_mymemory(self):
        with patch.object(P, "_request", return_value={"responseData": {"translatedText": "你好"}}):
            r = P.translate(self.cfg, {"text": "hello", "provider": "mymemory",
                                       "source": "en", "target": "zh-CN"})
        self.assertEqual(r["text"], "你好")
        self.assertEqual(r["provider"], "mymemory")
        self.assertEqual(r["chunks"], 1)

    def test_google(self):
        with patch.object(P, "_request", return_value=[[["你好", "hello"]]]):
            r = P.translate(self.cfg, {"text": "hello", "provider": "google"})
        self.assertEqual(r["text"], "你好")

    def test_mymemory_autodetect_when_source_is_auto(self):
        """MyMemory 必须用 autodetect|zh，传 auto|zh 会返回空译文。"""
        with patch.object(P, "_request", return_value={"responseData": {"translatedText": "你好"}}) as m:
            r = P.translate(self.cfg, {"text": "hello", "provider": "mymemory",
                                       "source": "auto", "target": "zh-CN"})
        self.assertEqual(r["text"], "你好")
        self.assertIn("autodetect%7Czh", m.call_args.args[0])

    def test_google_keeps_auto_source(self):
        with patch.object(P, "_request", return_value=[[["你好"]]]) as m:
            P.translate(self.cfg, {"text": "hello", "provider": "google", "source": "auto"})
        self.assertIn("sl=auto", m.call_args.args[0])

    def test_libretranslate(self):
        with patch.object(P, "_request", return_value={"translatedText": "salut"}) as m:
            r = P.translate(self.cfg, {"text": "hello", "provider": "libretranslate",
                                       "source": "en", "target": "fr"})
        self.assertEqual(r["text"], "salut")
        self.assertEqual(m.call_args.kwargs["method"], "POST")

    def test_lingva(self):
        with patch.object(P, "_request", return_value={"translation": "译文"}):
            r = P.translate(self.cfg, {"text": "hello", "provider": "lingva"})
        self.assertEqual(r["text"], "译文")

    def test_custom_provider(self):
        self.cfg["translate"]["providers"]["custom"]["endpoint"] = "http://127.0.0.1:9/t"
        with patch.object(P, "_request", return_value={"translatedText": "自定义"}):
            r = P.translate(self.cfg, {"text": "hello", "provider": "custom"})
        self.assertEqual(r["text"], "自定义")

    def test_long_text_is_chunked(self):
        text = "hello world " * 100  # 1200 字符
        with patch.object(P, "_request", return_value={"responseData": {"translatedText": "块"}}):
            r = P.translate(self.cfg, {"text": text, "provider": "mymemory"})
        self.assertGreater(r["chunks"], 1)
        self.assertEqual(r["text"].count("块"), r["chunks"])

    def test_empty_text_raises(self):
        with self.assertRaises(P.ProviderError):
            P.translate(self.cfg, {"text": "   "})

    def test_unknown_provider_raises(self):
        with self.assertRaises(P.ProviderError):
            P.translate(self.cfg, {"text": "x", "provider": "nope"})

    def test_custom_without_endpoint_raises(self):
        with self.assertRaises(P.ProviderError):
            P.translate(self.cfg, {"text": "x", "provider": "custom"})

    def test_http_error_is_wrapped(self):
        err = urllib.error.HTTPError("http://x", 429, "Too Many Requests", {}, io.BytesIO(b"rate limit"))
        with patch("urllib.request.urlopen", side_effect=err):
            with self.assertRaises(P.ProviderError) as cm:
                P.translate(self.cfg, {"text": "hello", "provider": "mymemory"})
        self.assertIn("429", str(cm.exception))


class LLMTest(unittest.TestCase):
    def setUp(self):
        self.cfg = copy.deepcopy(DEFAULTS)
        self.cfg["llm"]["profiles"]["test"] = {
            "name": "Test", "type": "openai", "base_url": "http://127.0.0.1:1/v1",
            "api_key": "sk-test", "model": "m1", "temperature": 0.2,
        }

    def test_openai_compatible(self):
        resp = {"choices": [{"message": {"content": "```markdown\n# 美化后\n```"}}]}
        with patch.object(P, "_request", return_value=resp) as m:
            r = P.llm_complete(self.cfg, {"text": "# 原文", "action": "beautify",
                                          "profile": "test"})
        self.assertEqual(r["text"], "# 美化后")
        self.assertEqual(r["action_name"], "格式美化")
        url = m.call_args.args[0]
        self.assertTrue(url.endswith("/chat/completions"))
        payload = m.call_args.kwargs["data"]
        self.assertEqual(payload["model"], "m1")
        self.assertEqual(payload["temperature"], 0.2)
        self.assertFalse(payload["stream"])
        self.assertEqual(m.call_args.kwargs["headers"]["Authorization"], "Bearer sk-test")

    def test_base_url_already_full(self):
        self.cfg["llm"]["profiles"]["test"]["base_url"] = "http://x/v1/chat/completions"
        resp = {"choices": [{"message": {"content": "ok"}}]}
        with patch.object(P, "_request", return_value=resp) as m:
            P.llm_complete(self.cfg, {"text": "x", "profile": "test"})
        self.assertTrue(m.call_args.args[0].endswith("/chat/completions"))
        self.assertNotIn("/chat/completions/chat/completions", m.call_args.args[0])

    def test_anthropic(self):
        self.cfg["llm"]["profiles"]["a"] = {"name": "A", "type": "anthropic",
            "base_url": "https://api.anthropic.com", "api_key": "k", "model": "claude"}
        resp = {"content": [{"type": "text", "text": "anthropic 结果"}]}
        with patch.object(P, "_request", return_value=resp) as m:
            r = P.llm_complete(self.cfg, {"text": "x", "profile": "a", "action": "polish"})
        self.assertEqual(r["text"], "anthropic 结果")
        self.assertEqual(m.call_args.kwargs["headers"]["x-api-key"], "k")
        self.assertIn("system", m.call_args.kwargs["data"])

    def test_inline_profile(self):
        resp = {"choices": [{"message": {"content": "inline"}}]}
        inline = {"type": "openai", "base_url": "http://local/v1", "api_key": "", "model": "m"}
        with patch.object(P, "_request", return_value=resp):
            r = P.llm_complete(self.cfg, {"text": "x", "profile": "__inline__",
                                          "inline_profile": inline})
        self.assertEqual(r["text"], "inline")

    def test_missing_profile_raises(self):
        with self.assertRaises(P.ProviderError):
            P.llm_complete(self.cfg, {"text": "x", "profile": "absent"})

    def test_empty_text_raises(self):
        with self.assertRaises(P.ProviderError):
            P.llm_complete(self.cfg, {"text": "", "profile": "test"})

    def test_bad_response_raises(self):
        with patch.object(P, "_request", return_value={"unexpected": 1}):
            with self.assertRaises(P.ProviderError):
                P.llm_complete(self.cfg, {"text": "x", "profile": "test"})

    def test_llm_test(self):
        resp = {"choices": [{"message": {"content": "OK"}}]}
        with patch.object(P, "_request", return_value=resp):
            r = P.llm_test(self.cfg, {"profile": "test"})
        self.assertTrue(r["ok"])
        self.assertEqual(r["reply"], "OK")

    def test_all_actions_build_prompts(self):
        for a in ["beautify", "polish", "rewrite", "portable", "summarize", "custom"]:
            msgs = P.build_messages(a, "x", "自定义指令")
            self.assertEqual(len(msgs), 2)
            self.assertTrue(msgs[0]["content"])


if __name__ == "__main__":
    unittest.main()
