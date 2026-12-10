"""扩展服务回归测试：国内翻译源、语言下拉映射、HTTP 代理、国内云 LLM。

所有外部请求均 mock，不产生真实网络调用。
"""

import copy
import hashlib
import json
import unittest
import urllib.parse
import urllib.request
from unittest.mock import patch

from mdflow.config import DEFAULTS, LANGUAGES, LLM_PRESETS, TRANSLATE_PROVIDERS
from mdflow import providers as P


class _Resp:
    """最小的 urlopen 响应替身。"""

    def __init__(self, raw=b'{"ok":1}'):
        self.raw = raw

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return self.raw


class LanguageMapTest(unittest.TestCase):
    def test_language_codes_unique_and_standard(self):
        codes = [x["code"] for x in LANGUAGES]
        self.assertEqual(len(codes), len(set(codes)))
        self.assertIn("auto", codes)
        self.assertIn("zh-CN", codes)
        self.assertIn("en", codes)
        self.assertTrue(all(x.get("name") for x in LANGUAGES))

    def test_provider_lang_conversions(self):
        cases = [
            ("baidu", "zh-CN", "zh"), ("baidu", "ja", "jp"), ("baidu", "ko", "kor"),
            ("baidu", "zh-TW", "cht"), ("youdao", "zh-CN", "zh-CHS"),
            ("youdao", "en", "EN"), ("deepl", "zh-CN", "ZH"),
            ("deepl", "en", "EN-US"), ("azure", "zh-CN", "zh-Hans"),
            ("google", "zh-CN", "zh-CN"), ("google", "zh-TW", "zh-TW"),
            ("caiyun", "ja", "ja"), ("libretranslate", "fr", "fr"),
        ]
        for provider, code, expected in cases:
            with self.subTest(provider=provider, code=code):
                self.assertEqual(P.provider_lang(provider, code), expected)

    def test_deepl_source_strips_region_suffix(self):
        # DeepL 的 source_lang 不认 EN-US，target_lang 才认
        self.assertEqual(P.provider_lang("deepl", "en", is_source=True), "EN")
        self.assertEqual(P.provider_lang("deepl", "pt", is_source=True), "PT")

    def test_auto_detect_codes(self):
        self.assertEqual(P.provider_lang("mymemory", "auto", True), "autodetect")
        self.assertEqual(P.provider_lang("libretranslate", "auto", True), "autodetect")
        self.assertEqual(P.provider_lang("baidu", "auto", True), "auto")
        self.assertEqual(P.provider_lang("youdao", "auto", True), "auto")
        self.assertEqual(P.provider_lang("deepl", "auto", True), "")

    def test_unknown_code_falls_back_gracefully(self):
        self.assertEqual(P.provider_lang("google", "xx-YY"), "xx")

    def test_validate_lang_rejects_unsupported_combinations(self):
        with self.assertRaises(P.ProviderError) as cm:
            P._validate_lang("deepl", "auto", "hi")
        self.assertIn("DeepL", str(cm.exception))
        with self.assertRaises(P.ProviderError) as cm:
            P._validate_lang("caiyun", "ja", "en")
        self.assertIn("中文", str(cm.exception))
        P._validate_lang("caiyun", "auto", "zh-CN")
        P._validate_lang("deepl", "auto", "en")

    def test_catalog_exposes_languages(self):
        cat = P.provider_catalog()
        self.assertEqual(len(cat["languages"]), len(LANGUAGES))
        self.assertTrue(any(p["id"] == "hunyuan" for p in cat["llm_presets"]))


class DomesticTranslateTest(unittest.TestCase):
    def setUp(self):
        self.cfg = copy.deepcopy(DEFAULTS)
        self.cfg["translate"]["providers"]["baidu"]["api_key"] = "20240101000000001:bd-secret"
        self.cfg["translate"]["providers"]["youdao"]["api_key"] = "yd-app:yd-secret"
        self.cfg["translate"]["providers"]["caiyun"]["api_key"] = "cy-token"
        self.cfg["translate"]["providers"]["deepl"]["api_key"] = "dl-key"
        self.cfg["translate"]["providers"]["azure"]["api_key"] = "az-key:chinaeast2"

    def test_baidu_signature_and_form(self):
        resp = {"from": "en", "to": "zh", "trans_result": [{"src": "hello", "dst": "你好"}]}
        with patch.object(P, "_request", return_value=resp) as m:
            r = P.translate(self.cfg, {"text": "hello", "provider": "baidu",
                                       "source": "en", "target": "zh-CN"})
        self.assertEqual(r["text"], "你好")
        kw = m.call_args.kwargs
        self.assertEqual(kw["method"], "POST")
        form = kw["form"]
        self.assertEqual(form["appid"], "20240101000000001")
        self.assertEqual(form["from"], "en")
        self.assertEqual(form["to"], "zh")
        expected = hashlib.md5(
            f"20240101000000001hello{form['salt']}bd-secret".encode("utf-8")).hexdigest()
        self.assertEqual(form["sign"], expected)
        self.assertNotIn("bd-secret", str(form))

    def test_baidu_maps_languages_and_reports_api_error(self):
        with patch.object(P, "_request", return_value={
                "error_code": "52001", "error_msg": "请求超时"}) as m:
            with self.assertRaises(P.ProviderError) as cm:
                P.translate(self.cfg, {"text": "hello", "provider": "baidu",
                                       "source": "auto", "target": "ja"})
        self.assertEqual(m.call_args.kwargs["form"]["from"], "auto")
        self.assertEqual(m.call_args.kwargs["form"]["to"], "jp")
        self.assertIn("52001", str(cm.exception))

    def test_youdao_v3_signature(self):
        resp = {"errorCode": "0", "translation": ["你好"], "l": "EN2zh-CHS"}
        with patch.object(P, "_request", return_value=resp) as m:
            r = P.translate(self.cfg, {"text": "hello", "provider": "youdao",
                                       "source": "en", "target": "zh-CN"})
        self.assertEqual(r["text"], "你好")
        form = m.call_args.kwargs["form"]
        self.assertEqual(form["appKey"], "yd-app")
        self.assertEqual(form["from"], "EN")
        self.assertEqual(form["to"], "zh-CHS")
        self.assertEqual(form["signType"], "v3")
        expected = hashlib.sha256(
            f"yd-apphello{form['salt']}{form['curtime']}yd-secret".encode("utf-8")).hexdigest()
        self.assertEqual(form["sign"], expected)

    def test_youdao_long_query_input_rule(self):
        text = "a" * 25
        with patch.object(P, "_request", return_value={"errorCode": "0", "translation": ["ok"]}) as m:
            P.translate(self.cfg, {"text": text, "provider": "youdao", "source": "auto"})
        form = m.call_args.kwargs["form"]
        inp = f"{text[:10]}{len(text)}{text[-10:]}"
        expected = hashlib.sha256(
            f"yd-app{inp}{form['salt']}{form['curtime']}yd-secret".encode("utf-8")).hexdigest()
        self.assertEqual(form["sign"], expected)

    def test_youdao_error_code_raises(self):
        with patch.object(P, "_request", return_value={"errorCode": "108"}):
            with self.assertRaises(P.ProviderError) as cm:
                P.translate(self.cfg, {"text": "x", "provider": "youdao"})
        self.assertIn("108", str(cm.exception))

    def test_caiyun_trans_type_and_token_header(self):
        with patch.object(P, "_request", return_value={"target": ["你好"]}) as m:
            r = P.translate(self.cfg, {"text": "hello", "provider": "caiyun",
                                       "source": "en", "target": "zh-CN"})
        self.assertEqual(r["text"], "你好")
        kw = m.call_args.kwargs
        self.assertEqual(kw["data"]["trans_type"], "en2zh")
        self.assertEqual(kw["data"]["source"], ["hello"])
        self.assertEqual(kw["headers"]["x-authorization"], "token cy-token")

    def test_caiyun_auto_source(self):
        with patch.object(P, "_request", return_value={"target": ["你好"]}) as m:
            P.translate(self.cfg, {"text": "hello", "provider": "caiyun", "source": "auto"})
        self.assertEqual(m.call_args.kwargs["data"]["trans_type"], "auto2zh")

    def test_deepl_payload_and_auth_header(self):
        resp = {"translations": [{"detected_source_language": "EN", "text": "你好"}]}
        with patch.object(P, "_request", return_value=resp) as m:
            r = P.translate(self.cfg, {"text": "hello", "provider": "deepl",
                                       "source": "auto", "target": "zh-CN"})
        self.assertEqual(r["text"], "你好")
        kw = m.call_args.kwargs
        self.assertEqual(kw["data"], {"text": ["hello"], "target_lang": "ZH"})
        self.assertEqual(kw["headers"]["Authorization"], "DeepL-Auth-Key dl-key")

    def test_deepl_explicit_source_lang(self):
        with patch.object(P, "_request", return_value={"translations": [{"text": "Hello"}]}) as m:
            P.translate(self.cfg, {"text": "你好", "provider": "deepl",
                                   "source": "en", "target": "fr"})
        self.assertEqual(m.call_args.kwargs["data"]["source_lang"], "EN")
        self.assertEqual(m.call_args.kwargs["data"]["target_lang"], "FR")

    def test_azure_body_and_headers(self):
        resp = [{"translations": [{"text": "你好", "to": "zh-Hans"}]}]
        with patch.object(P, "_request", return_value=resp) as m:
            r = P.translate(self.cfg, {"text": "hello", "provider": "azure",
                                       "source": "en", "target": "zh-CN"})
        self.assertEqual(r["text"], "你好")
        kw = m.call_args.kwargs
        url = m.call_args.args[0]
        self.assertIn("api-version=3.0", url)
        self.assertIn("to=zh-Hans", url)
        self.assertIn("from=en", url)
        self.assertEqual(json.loads(kw["raw_body"].decode("utf-8")), [{"Text": "hello"}])
        self.assertEqual(kw["headers"]["Ocp-Apim-Subscription-Key"], "az-key")
        self.assertEqual(kw["headers"]["Ocp-Apim-Subscription-Region"], "chinaeast2")
        self.assertIn("charset=utf-8", kw["headers"]["Content-Type"])

    def test_composite_key_format_is_validated(self):
        for bad in ["", "onlyone", ":secret", "appid:"]:
            self.cfg["translate"]["providers"]["baidu"]["api_key"] = bad
            with self.subTest(key=bad):
                with self.assertRaises(P.ProviderError):
                    P.translate(self.cfg, {"text": "x", "provider": "baidu"})

    def test_missing_token_raises(self):
        self.cfg["translate"]["providers"]["caiyun"]["api_key"] = ""
        with self.assertRaises(P.ProviderError) as cm:
            P.translate(self.cfg, {"text": "x", "provider": "caiyun"})
        self.assertIn("Token", str(cm.exception))

    def test_all_providers_have_endpoint_and_hint(self):
        ids = {p["id"] for p in TRANSLATE_PROVIDERS}
        self.assertTrue({"baidu", "youdao", "caiyun", "deepl", "azure"} <= ids)
        for p in TRANSLATE_PROVIDERS:
            self.assertTrue(p.get("hint"), p["id"])
            if p["id"] != "custom":
                self.assertTrue(p["endpoint"].startswith("https://"), p["id"])
        cfg_ids = set(DEFAULTS["translate"]["providers"])
        self.assertEqual(ids, cfg_ids)


class ProxyTest(unittest.TestCase):
    def tearDown(self):
        P.configure_proxy({"network": {"proxy": {"enabled": False}}})
        self.assertFalse(P.proxy_settings()["enabled"])

    def test_default_proxy_values_are_127_0_0_1_7890(self):
        p = DEFAULTS["network"]["proxy"]
        self.assertFalse(p["enabled"], "默认不启用，避免没跑代理的用户全部请求失败")
        self.assertEqual(p["host"], "127.0.0.1")
        self.assertEqual(p["port"], 7890)

    def test_configure_proxy_normalizes_invalid_port(self):
        P.configure_proxy({"network": {"proxy": {
            "enabled": True, "host": "192.168.1.5", "port": "abc"}}})
        self.assertEqual(P.proxy_settings()["port"], 7890)
        P.configure_proxy({"network": {"proxy": {
            "enabled": True, "host": "192.168.1.5", "port": 70000}}})
        self.assertEqual(P.proxy_settings()["port"], 7890)

    def test_remote_requests_use_configured_proxy(self):
        P.configure_proxy({"network": {"proxy": {
            "enabled": True, "host": "127.0.0.1", "port": 7890}}})
        opener = P.proxy_opener_for("https://api.openai.com/v1/chat/completions")
        self.assertIsNotNone(opener)
        handler = next(h for h in opener.handlers
                       if isinstance(h, urllib.request.ProxyHandler))
        self.assertEqual(handler.proxies["https"], "http://127.0.0.1:7890")
        self.assertEqual(handler.proxies["http"], "http://127.0.0.1:7890")

    def test_local_llm_never_goes_through_proxy(self):
        P.configure_proxy({"network": {"proxy": {
            "enabled": True, "host": "127.0.0.1", "port": 7890}}})
        for url in ("http://127.0.0.1:11434/v1/chat/completions",
                    "http://localhost:1234/v1/chat/completions",
                    "http://[::1]:8000/v1/chat/completions"):
            opener = P.proxy_opener_for(url)
            # build_opener 会丢掉 proxies 为空的 ProxyHandler，即完全直连
            proxy_handlers = [h for h in opener.handlers
                              if isinstance(h, urllib.request.ProxyHandler) and h.proxies]
            self.assertEqual(proxy_handlers, [], url)

    def test_disabled_proxy_keeps_default_urlopen(self):
        P.configure_proxy({"network": {"proxy": {"enabled": False}}})
        self.assertIsNone(P.proxy_opener_for("https://api.openai.com/v1"))

    def test_request_form_and_raw_body_encoding(self):
        with patch("urllib.request.urlopen", return_value=_Resp()) as m:
            P._request("http://x/t", method="POST", form={"q": "你好"})
        req = m.call_args.args[0]
        self.assertEqual(req.data, urllib.parse.urlencode({"q": "你好"}).encode("utf-8"))
        self.assertEqual(req.get_header("Content-type"), "application/x-www-form-urlencoded")

        with patch("urllib.request.urlopen", return_value=_Resp()) as m:
            P._request("http://x/t", method="POST", raw_body=b'[{"Text":"hi"}]',
                       headers={"Content-Type": "application/json; charset=utf-8"})
        req = m.call_args.args[0]
        self.assertEqual(req.data, b'[{"Text":"hi"}]')
        self.assertEqual(req.get_header("Content-type"), "application/json; charset=utf-8")


class DomesticLLMTest(unittest.TestCase):
    def test_presets_include_domestic_platforms(self):
        ids = {p["id"] for p in LLM_PRESETS}
        self.assertTrue({"qwen", "hunyuan", "qianfan", "ark", "siliconflow"} <= ids)
        by_id = {p["id"]: p for p in LLM_PRESETS}
        self.assertIn("dashscope.aliyuncs.com", by_id["qwen"]["base_url"])
        self.assertIn("hunyuan.cloud.tencent.com", by_id["hunyuan"]["base_url"])
        self.assertIn("qianfan.baidubce.com/v2", by_id["qianfan"]["base_url"])
        self.assertIn("volces.com/api/v3", by_id["ark"]["base_url"])
        self.assertIn("siliconflow.cn/v1", by_id["siliconflow"]["base_url"])
        for p in LLM_PRESETS:
            if p["id"] != "custom":
                self.assertTrue(p["base_url"].startswith(("http://", "https://")), p["id"])

    def test_default_profiles_are_not_only_ollama(self):
        profiles = DEFAULTS["llm"]["profiles"]
        self.assertGreaterEqual(len(profiles), 10)
        self.assertEqual(DEFAULTS["llm"]["active_profile"], "ollama")
        self.assertTrue(profiles["hunyuan"]["need_key"])
        self.assertTrue(profiles["qianfan"]["need_key"])
        self.assertFalse(profiles["ollama"]["need_key"])
        self.assertEqual(profiles["hunyuan"]["base_url"],
                         next(p["base_url"] for p in LLM_PRESETS if p["id"] == "hunyuan"))

    def test_cloud_profile_without_key_gives_clear_error(self):
        cfg = copy.deepcopy(DEFAULTS)
        with patch.object(P, "_request") as m:
            with self.assertRaises(P.ProviderError) as cm:
                P.llm_complete(cfg, {"text": "x", "profile": "hunyuan"})
            m.assert_not_called()
        self.assertIn("API Key", str(cm.exception))
        self.assertIn("腾讯混元", str(cm.exception))

    def test_cloud_profile_with_key_builds_correct_url(self):
        cfg = copy.deepcopy(DEFAULTS)
        cfg["llm"]["profiles"]["hunyuan"]["api_key"] = "hk-test"
        resp = {"choices": [{"message": {"content": "结果"}}]}
        with patch.object(P, "_request", return_value=resp) as m:
            r = P.llm_complete(cfg, {"text": "x", "profile": "hunyuan"})
        self.assertEqual(r["text"], "结果")
        self.assertEqual(m.call_args.args[0],
                         "https://api.hunyuan.cloud.tencent.com/v1/chat/completions")
        self.assertEqual(m.call_args.kwargs["data"]["model"], "hunyuan-turbos-latest")

    def test_llm_test_also_checks_key(self):
        cfg = copy.deepcopy(DEFAULTS)
        with self.assertRaises(P.ProviderError):
            P.llm_test(cfg, {"profile": "qianfan"})


if __name__ == "__main__":
    unittest.main()
