"""MdFlow 配置管理：加载 / 合并 / 掩码 / 持久化。

配置文件是项目根目录下的 ``config.json``（已被 .gitignore 忽略）。
启动即载入；前端 GET 时密钥以 ``********`` 掩码返回，PUT 时若值仍是掩码则保留原值，
避免前端回传把真实 key 覆盖掉。
"""

from __future__ import annotations

import copy
import json
import os
from pathlib import Path
from typing import Any

MASK = "********"
SECRET_KEYS = {"api_key", "key", "token", "secret"}

# 预置的 OpenAI 兼容服务，用户一键填入即可用。
# 国内平台的 base_url / 模型名均按各家官方「OpenAI 兼容」文档填写；
# 模型标识会随平台迭代，用户可在设置里直接改「模型名」，不必改代码。
LOCAL_LLM_IDS = {"ollama", "lmstudio", "vllm", "llamacpp"}

LLM_PRESETS: list[dict[str, str]] = [
    {"id": "openai", "name": "OpenAI", "base_url": "https://api.openai.com/v1", "model": "gpt-4o-mini", "hint": "需 API Key"},
    {"id": "deepseek", "name": "DeepSeek", "base_url": "https://api.deepseek.com/v1", "model": "deepseek-chat", "hint": "需 API Key"},
    {"id": "moonshot", "name": "Moonshot / Kimi", "base_url": "https://api.moonshot.cn/v1", "model": "moonshot-v1-8k", "hint": "需 API Key"},
    {"id": "qwen", "name": "阿里云百炼 / 通义千问", "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1", "model": "qwen-plus", "hint": "需百炼 API Key（北京地域）；模型名可在控制台替换"},
    {"id": "zhipu", "name": "智谱 GLM", "base_url": "https://open.bigmodel.cn/api/paas/v4", "model": "glm-4-flash", "hint": "需 API Key，有免费模型"},
    {"id": "hunyuan", "name": "腾讯混元", "base_url": "https://api.hunyuan.cloud.tencent.com/v1", "model": "hunyuan-turbos-latest", "hint": "需混元 API Key；可换 hunyuan-lite / hunyuan-t1-latest"},
    {"id": "qianfan", "name": "百度千帆 / 文心", "base_url": "https://qianfan.baidubce.com/v2", "model": "ernie-3.5-8k", "hint": "需千帆 API Key；V2 兼容接口，模型名可在控制台复制替换"},
    {"id": "ark", "name": "火山方舟 / 豆包", "base_url": "https://ark.cn-beijing.volces.com/api/v3", "model": "doubao-seed-2-1-pro-260915", "hint": "需方舟 API Key；模型请填控制台的推理接入点 ID"},
    {"id": "siliconflow", "name": "硅基流动 SiliconFlow", "base_url": "https://api.siliconflow.cn/v1", "model": "deepseek-ai/DeepSeek-V3", "hint": "需 API Key；模型广场可复制完整名称"},
    {"id": "ollama", "name": "Ollama（本地）", "base_url": "http://127.0.0.1:11434/v1", "model": "qwen2.5:7b", "hint": "本地部署，通常无需 Key"},
    {"id": "lmstudio", "name": "LM Studio（本地）", "base_url": "http://127.0.0.1:1234/v1", "model": "local-model", "hint": "本地部署，通常无需 Key"},
    {"id": "vllm", "name": "vLLM / LocalAI（本地）", "base_url": "http://127.0.0.1:8000/v1", "model": "local-model", "hint": "本地部署，通常无需 Key"},
    {"id": "llamacpp", "name": "llama.cpp server（本地）", "base_url": "http://127.0.0.1:8080/v1", "model": "local-model", "hint": "本地部署，通常无需 Key"},
    {"id": "custom", "name": "自定义 OpenAI 兼容", "base_url": "", "model": "", "hint": "填任意兼容 /chat/completions 的地址"},
]

# 翻译服务。key 格式写在 hint 里，统一放在设置面板的「API Key」输入框，不新增字段。
# 带 : 的复合 key（APPID:密钥 / 密钥:区域）在 providers.py 里拆分。
TRANSLATE_PROVIDERS: list[dict[str, Any]] = [
    {
        "id": "mymemory", "name": "MyMemory", "need_key": False,
        "endpoint": "https://api.mymemory.translated.net/get",
        "hint": "免费匿名额度约 5000 字符/天，无需注册",
    },
    {
        "id": "google", "name": "Google Translate (gtx)", "need_key": False,
        "endpoint": "https://translate.googleapis.com/translate_a/single",
        "hint": "免费公共端点，非官方契约，可能限流",
    },
    {
        "id": "libretranslate", "name": "LibreTranslate", "need_key": False,
        "endpoint": "https://libretranslate.com/translate",
        "hint": "开源可自托管；公共实例可能需 key，可在设置里改 endpoint 与 key",
    },
    {
        "id": "lingva", "name": "Lingva", "need_key": False,
        "endpoint": "https://lingva.ml/api/v1",
        "hint": "开源 Google 翻译代理，实例地址可在设置里替换",
    },
    {
        "id": "baidu", "name": "百度翻译", "need_key": True,
        "endpoint": "https://fanyi-api.baidu.com/api/trans/vip/translate",
        "hint": "国内；需填 APPID:密钥（开发者信息里查看）；标准版免费额度，签名 MD5 自动计算",
    },
    {
        "id": "youdao", "name": "有道智云翻译", "need_key": True,
        "endpoint": "https://openapi.youdao.com/api",
        "hint": "国内；需填 应用ID:应用密钥（有道智云控制台）；v3 SHA256 签名自动计算",
    },
    {
        "id": "caiyun", "name": "彩云小译", "need_key": True,
        "endpoint": "https://api.interpreter.caiyunai.com/v1/translator",
        "hint": "国内；需填小译 Token；新用户有 100 万字免费额度，中英日韩等互译质量好",
    },
    {
        "id": "deepl", "name": "DeepL", "need_key": True,
        "endpoint": "https://api-free.deepl.com/v2/translate",
        "hint": "需填 DeepL Auth Key；Pro 用户把 endpoint 换成 https://api.deepl.com/v2/translate",
    },
    {
        "id": "azure", "name": "微软 Azure 翻译", "need_key": True,
        "endpoint": "https://api.cognitive.microsofttranslator.com/translate",
        "hint": "需填 密钥:区域（如 xxxx:chinaeast2）；国内可把 endpoint 换成世纪互联地址",
    },
    {
        "id": "custom", "name": "自定义 HTTP 翻译", "need_key": False,
        "endpoint": "",
        "hint": "POST JSON {q, source, target, api_key}，返回 {translatedText} 或 {text}",
    },
]

# 翻译语言下拉的唯一数据源。code 是内部标准码，各服务字段是该服务的语言码；
# 缺省时用 short（再缺省就用 code 的连字符前段）。auto 只作源语言。
LANGUAGES: list[dict[str, str]] = [
    {"code": "auto", "name": "自动检测"},
    {"code": "zh-CN", "name": "简体中文", "short": "zh", "baidu": "zh", "youdao": "zh-CHS",
     "caiyun": "zh", "deepl": "ZH", "azure": "zh-Hans", "google": "zh-CN"},
    {"code": "zh-TW", "name": "繁体中文", "short": "zh", "baidu": "cht", "youdao": "zh-CHT",
     "azure": "zh-Hant", "google": "zh-TW"},
    {"code": "en", "name": "英语", "short": "en", "youdao": "EN", "deepl": "EN-US", "azure": "en"},
    {"code": "ja", "name": "日语", "short": "ja", "baidu": "jp", "caiyun": "ja", "deepl": "JA"},
    {"code": "ko", "name": "韩语", "short": "ko", "baidu": "kor", "caiyun": "ko", "deepl": "KO"},
    {"code": "fr", "name": "法语", "short": "fr", "baidu": "fra", "deepl": "FR"},
    {"code": "de", "name": "德语", "short": "de", "deepl": "DE"},
    {"code": "es", "name": "西班牙语", "short": "es", "baidu": "spa", "deepl": "ES"},
    {"code": "ru", "name": "俄语", "short": "ru", "deepl": "RU"},
    {"code": "it", "name": "意大利语", "short": "it", "deepl": "IT"},
    {"code": "pt", "name": "葡萄牙语", "short": "pt", "baidu": "pt", "deepl": "PT-PT"},
    {"code": "nl", "name": "荷兰语", "short": "nl", "deepl": "NL"},
    {"code": "pl", "name": "波兰语", "short": "pl", "deepl": "PL"},
    {"code": "tr", "name": "土耳其语", "short": "tr", "deepl": "TR"},
    {"code": "ar", "name": "阿拉伯语", "short": "ar", "baidu": "ara", "deepl": "AR"},
    {"code": "th", "name": "泰语", "short": "th", "deepl": "TH"},
    {"code": "vi", "name": "越南语", "short": "vi", "baidu": "vie", "deepl": "VI"},
    {"code": "id", "name": "印尼语", "short": "id", "deepl": "ID"},
    {"code": "uk", "name": "乌克兰语", "short": "uk", "deepl": "UK"},
    {"code": "cs", "name": "捷克语", "short": "cs", "deepl": "CS"},
    {"code": "sv", "name": "瑞典语", "short": "sv", "deepl": "SV"},
    {"code": "da", "name": "丹麦语", "short": "da", "deepl": "DA"},
    {"code": "fi", "name": "芬兰语", "short": "fi", "deepl": "FI"},
]

AI_ACTIONS: list[dict[str, str]] = [
    {"id": "beautify", "name": "格式美化", "desc": "整理标题层级、列表、表格、代码块与空行，不改原意"},
    {"id": "polish", "name": "润色", "desc": "改善措辞与流畅度，保持内容与结构不变"},
    {"id": "rewrite", "name": "重新撰写", "desc": "在保留核心信息的前提下重写表达"},
    {"id": "portable", "name": "通用 Markdown 重写", "desc": "改写为兼容各主流平台的最大公约数 Markdown"},
    {"id": "summarize", "name": "生成摘要", "desc": "提炼要点，输出简短摘要"},
    {"id": "custom", "name": "自定义指令", "desc": "使用你自己填写的指令处理文本"},
]

THEMES: list[dict[str, str]] = [
    {"id": "xuanzhi", "name": "宣纸", "mode": "light"},
    {"id": "light", "name": "素白", "mode": "light"},
    {"id": "github-light", "name": "GitHub Light", "mode": "light"},
    {"id": "sepia", "name": "旧书", "mode": "light"},
    {"id": "eye-care", "name": "护眼绿", "mode": "light"},
    {"id": "sakura", "name": "樱", "mode": "light"},
    {"id": "solarized-light", "name": "Solarized Light", "mode": "light"},
    {"id": "dark", "name": "极夜", "mode": "dark"},
    {"id": "github-dark", "name": "GitHub Dark", "mode": "dark"},
    {"id": "nord", "name": "Nord", "mode": "dark"},
    {"id": "gruvbox", "name": "Gruvbox Dark", "mode": "dark"},
    {"id": "catppuccin", "name": "Catppuccin Mocha", "mode": "dark"},
    {"id": "solarized-dark", "name": "Solarized Dark", "mode": "dark"},
    {"id": "deep-blue", "name": "深海蓝", "mode": "dark"},
]

def _default_llm_profiles() -> dict[str, Any]:
    """把 LLM_PRESETS 直接变成可选配置，避免「下拉里只有 Ollama」。"""
    return {
        p["id"]: {
            "name": p["name"], "type": "openai", "base_url": p["base_url"],
            "api_key": "", "model": p["model"], "temperature": 0.3,
            "need_key": p["id"] not in LOCAL_LLM_IDS,
        }
        for p in LLM_PRESETS if p["id"] != "custom"
    }


DEFAULTS: dict[str, Any] = {
    "version": 1,
    "vault": "",                      # 空 = 项目根目录下 data/
    "server": {"host": "127.0.0.1", "port": 8765, "token": "", "open_browser": True},
    "network": {
        "proxy": {
            "enabled": False,         # 默认不开，避免没跑代理的用户全部请求失败
            "host": "127.0.0.1",     # Clash / V2Ray 等本地代理默认 IP
            "port": 7890,            # 默认 HTTP 混合端口
        },
    },
    "ui": {
        "theme": "xuanzhi",
        "font_size": 16,
        "sidebar_width": 272,
        "show_toc": True,
        "default_mode": "preview",   # 打开笔记默认预览
        "auto_save_draft": True,
    },
    "render": {
        "source": "auto",             # auto = 本地 vendor 优先，缺失回退 CDN；local / cdn
        "cdn": "https://cdn.jsdelivr.net/npm",
        "allow_html_forms": True,     # 允许内嵌表单等 HTML 标签
        "allow_inline_script": False, # 默认禁止内嵌脚本（安全）
        "math_delimiters": "all",     # dollars / brackets / all
        "mermaid_theme": "default",
    },
    "translate": {
        "default_provider": "mymemory",
        "target_lang": "zh-CN",
        "source_lang": "auto",
        "timeout": 20,
        "providers": {p["id"]: {"endpoint": p["endpoint"], "api_key": ""}
                      for p in TRANSLATE_PROVIDERS},
    },
    "llm": {
        "active_profile": "ollama",   # 默认仍用本地，开箱不依赖任何云 Key
        "timeout": 120,
        "profiles": _default_llm_profiles(),
        "custom_instruction": "",
    },
    "import": {
        "ignore_dirs": ["vx_assets", "vx_notebook", "recycle_bin", ".git",
                        ".github", ".vuepress", "node_modules", ".mdflow", "__pycache__"],
        "extensions": [".md", ".markdown", ".mdown", ".txt"],
        "conflict": "skip",           # skip / overwrite / rename
        "keep_top_dir": True,         # 保留原一级目录，保证与 VNote / LearnData 树一致
        "category_mode": "auto",      # auto = 按一级目录推断
        "strip_space_in_filename": False,
        "path_map": {},               # 可选：中文路径 -> 英文缩写映射表
    },
}


def deep_merge(base: dict, patch: dict) -> dict:
    """递归合并，patch 中的 None 表示「不修改」。"""
    out = copy.deepcopy(base)
    for k, v in patch.items():
        if v is None:
            continue
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def _mask_tree(obj: Any, parent_key: str = "") -> Any:
    if isinstance(obj, dict):
        return {k: _mask_tree(v, k) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_mask_tree(v, parent_key) for v in obj]
    if parent_key in SECRET_KEYS and isinstance(obj, str) and obj:
        return MASK
    return obj


def _restore_secrets(patch: Any, current: Any, parent_key: str = "") -> Any:
    """PATCH 时把掩码还原成当前真实值；current 里没有就置空。"""
    if isinstance(patch, dict):
        cur = current if isinstance(current, dict) else {}
        return {k: _restore_secrets(v, cur.get(k), k) for k, v in patch.items()}
    if isinstance(patch, list):
        return [_restore_secrets(v, None, parent_key) for v in patch]
    if parent_key in SECRET_KEYS and patch == MASK:
        return current if isinstance(current, str) else ""
    return patch


class Config:
    def __init__(self, path: str | Path | None = None):
        self.path = Path(path) if path else Path(__file__).resolve().parent.parent / "config.json"
        self.data: dict[str, Any] = copy.deepcopy(DEFAULTS)
        self.load()

    def load(self) -> None:
        if self.path.is_file():
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    self.data = deep_merge(DEFAULTS, raw)
            except (OSError, json.JSONDecodeError) as exc:
                print(f"[MdFlow] 配置读取失败，使用默认值：{exc}")
        else:
            self.save()  # 首次启动生成默认配置

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)

    def get(self) -> dict:
        return copy.deepcopy(self.data)

    def public(self) -> dict:
        """给前端的配置（密钥掩码）。"""
        return _mask_tree(self.get())

    def update(self, patch: dict) -> dict:
        patch = _restore_secrets(patch, self.data)
        self.data = deep_merge(self.data, patch)
        self.save()
        return self.public()

    def vault_path(self, override: str | Path | None = None) -> Path:
        if override:
            return Path(override).expanduser().resolve()
        v = self.data.get("vault") or str(Path(__file__).resolve().parent.parent / "data")
        return Path(v).expanduser().resolve()
