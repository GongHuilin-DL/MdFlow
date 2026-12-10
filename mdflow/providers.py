"""外部服务适配层：免费翻译 + 云端 / 本地 LLM。

所有外部请求都从本机后端发出（不经过浏览器），因此没有 CORS 问题，
API Key 也不会出现在前端网络面板里。全部使用 Python 标准库 urllib，
项目零第三方依赖。
"""

from __future__ import annotations

import hashlib
import json
import random
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from typing import Any
from urllib.parse import urlparse

from .config import AI_ACTIONS, LANGUAGES, LLM_PRESETS, TRANSLATE_PROVIDERS

USER_AGENT = "MdFlow/1.0 (+local markdown notebook)"
_LOCAL_HOSTS = {"", "localhost", "127.0.0.1", "::1", "0.0.0.0"}

# 代理配置是进程级只读状态：服务启动与「保存设置」时刷新，所有外部请求共用。
_PROXY: dict[str, Any] = {"enabled": False, "host": "127.0.0.1", "port": 7890}


class ProviderError(Exception):
    pass


# ------------------------------------------------------------------ 通用 --

def configure_proxy(cfg: dict) -> None:
    """从应用配置刷新代理设置（启动时 / /api/config PUT 后调用）。"""
    p = ((cfg.get("network") or {}).get("proxy") or {})
    host = str(p.get("host") or "127.0.0.1").strip()
    try:
        port = int(p.get("port") or 7890)
    except (TypeError, ValueError):
        port = 7890
    if not 1 <= port <= 65535:
        port = 7890
    _PROXY.update({"enabled": bool(p.get("enabled")), "host": host, "port": port})


def proxy_settings() -> dict[str, Any]:
    return dict(_PROXY)


def proxy_opener_for(url: str):
    """返回该请求该用的 opener；None 表示沿用 urlopen 的默认行为。

    本机地址（Ollama / LM Studio / 自建服务）永远直连，否则一开代理本地模型就失联。
    """
    if not _PROXY["enabled"]:
        return None
    host = (urlparse(url).hostname or "").lower()
    if host in _LOCAL_HOSTS or host.endswith(".local"):
        return urllib.request.build_opener(urllib.request.ProxyHandler({}))
    proxy_url = f"http://{_PROXY['host']}:{_PROXY['port']}"
    return urllib.request.build_opener(
        urllib.request.ProxyHandler({"http": proxy_url, "https": proxy_url}))


def _request(url: str, *, method: str = "GET", data: Any = None,
             form: dict | None = None, raw_body: bytes | None = None,
             headers: dict | None = None, timeout: int = 20) -> Any:
    body = None
    hdr = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    if data is not None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        hdr["Content-Type"] = "application/json"
    elif form is not None:
        body = urllib.parse.urlencode(form).encode("utf-8")
        hdr["Content-Type"] = "application/x-www-form-urlencoded"
    elif raw_body is not None:
        body = raw_body
    if headers:
        hdr.update({k: v for k, v in headers.items() if v})
    req = urllib.request.Request(url, data=body, headers=hdr, method=method)
    opener = proxy_opener_for(url)
    open_fn = opener.open if opener is not None else urllib.request.urlopen
    try:
        with open_fn(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:400]
        raise ProviderError(f"服务返回 HTTP {exc.code}：{detail}") from exc
    except urllib.error.URLError as exc:
        raise ProviderError(f"无法连接服务：{exc.reason}") from exc
    except TimeoutError as exc:
        raise ProviderError(f"请求超时（{timeout}s），可检查网络或改用本地服务") from exc
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return raw


def _split_key(api_key: str, label: str) -> tuple[str, str]:
    """百度 / 有道 / Azure 都需要两个凭证，统一用「A:B」填在一个 Key 输入框里。"""
    raw = (api_key or "").strip()
    if not raw:
        raise ProviderError(f"请先在「设置 → 翻译」里填写 {label}")
    parts = raw.split(":", 1)
    if len(parts) != 2 or not parts[0].strip() or not parts[1].strip():
        raise ProviderError(f"{label} 格式不对，应为「{label}」，中间用英文冒号 : 分隔")
    return parts[0].strip(), parts[1].strip()


def chunk_text(text: str, size: int = 450) -> list[str]:
    """按段落切块，免费翻译接口普遍有单次长度限制。"""
    text = text or ""
    if len(text) <= size:
        return [text] if text else []
    paras = text.split("\n")
    out, cur = [], ""
    for para in paras:
        while len(para) > size:
            if cur:
                out.append(cur)
                cur = ""
            out.append(para[:size])
            para = para[size:]
        if len(cur) + len(para) + 1 > size:
            out.append(cur)
            cur = para
        else:
            cur = (cur + "\n" + para) if cur else para
    if cur:
        out.append(cur)
    return out


# ------------------------------------------------------------------ 翻译 --

_LANG_BY_CODE = {x["code"]: x for x in LANGUAGES}
# 各服务「自动检测源语言」的写法；空串表示「不传 source 参数，让服务端自己判」。
_AUTO_LANG = {
    "mymemory": "autodetect", "libretranslate": "autodetect",
    "baidu": "auto", "youdao": "auto", "google": "auto", "lingva": "auto",
    "caiyun": "auto", "deepl": "", "azure": "", "custom": "auto",
}


def lang_entry(code: str) -> dict[str, str]:
    return _LANG_BY_CODE.get(code, {"code": code, "name": code, "short": code.split("-")[0]})


def provider_lang(provider: str, code: str, is_source: bool = False) -> str:
    """内部标准语言码 → 该翻译服务实际需要的语言码。"""
    if code == "auto":
        return _AUTO_LANG.get(provider, "auto")
    entry = lang_entry(code)
    val = entry.get(provider) or entry.get("short") or entry["code"].split("-")[0]
    # DeepL 的源语言只接受不带地区后缀的码（EN-US → EN、PT-PT → PT）。
    if is_source and provider == "deepl":
        val = val.split("-")[0]
    return val


def _lang_pair(source: str, target: str) -> tuple[str, str]:
    src = (source or "auto").strip() or "auto"
    dst = (target or "zh-CN").strip() or "zh-CN"
    # 各服务对 zh-CN 的写法不一致，统一在 provider_lang 里转换
    return src, dst


def _validate_lang(provider: str, source: str, target: str) -> None:
    """把服务不支持的组合提前讲清楚，别让用户只看到一团 HTTP 错误。"""
    if provider == "deepl" and "deepl" not in lang_entry(target):
        raise ProviderError(f"DeepL 暂不支持目标语言「{lang_entry(target)['name']}」，请换用其它翻译服务")
    if (provider == "caiyun" and source not in ("auto", "zh-CN")
            and target not in ("zh-CN",)):
        raise ProviderError("彩云小译主要支持「中文 ↔ 其它语言」互译，请把源语言设为「自动检测」或换用其它服务")


def _translate_one(text: str, provider: str, endpoint: str, api_key: str,
                   source: str, target: str, timeout: int) -> str:
    src, dst = _lang_pair(source, target)

    if provider == "mymemory":
        # 自动识别必须传 autodetect，传 auto|zh 会返回空译文（已修过的回归点）
        langpair = f"{provider_lang('mymemory', src, True)}|{provider_lang('mymemory', dst)}"
        q = urllib.parse.urlencode({"q": text, "langpair": langpair})
        data = _request(f"{endpoint}?{q}", timeout=timeout)
        if not isinstance(data, dict):
            raise ProviderError("MyMemory 返回格式异常")
        rd = data.get("responseData") or {}
        out = rd.get("translatedText")
        if not out:
            raise ProviderError(f"MyMemory 未返回译文：{str(data)[:200]}")
        return str(out)

    if provider == "google":
        q = urllib.parse.urlencode({"client": "gtx",
                                    "sl": provider_lang("google", src, True),
                                    "tl": provider_lang("google", dst),
                                    "dt": "t", "q": text})
        data = _request(f"{endpoint}?{q}", timeout=timeout)
        if isinstance(data, list) and data and isinstance(data[0], list):
            return "".join(seg[0] for seg in data[0] if seg and seg[0])
        raise ProviderError("Google 公共端点返回格式异常（可能被限流）")

    if provider == "libretranslate":
        payload = {"q": text, "source": provider_lang("libretranslate", src, True),
                   "target": provider_lang("libretranslate", dst), "format": "text"}
        if api_key:
            payload["api_key"] = api_key
        data = _request(endpoint, method="POST", data=payload, timeout=timeout)
        out = data.get("translatedText") if isinstance(data, dict) else None
        if not out:
            raise ProviderError(f"LibreTranslate 未返回译文：{str(data)[:200]}")
        return str(out)

    if provider == "lingva":
        s = provider_lang("lingva", src, True)
        d = provider_lang("lingva", dst)
        url = (f"{endpoint.rstrip('/')}/{urllib.parse.quote(s)}/{urllib.parse.quote(d)}"
               f"/{urllib.parse.quote(text, safe='')}")
        data = _request(url, timeout=timeout)
        out = data.get("translation") if isinstance(data, dict) else None
        if not out:
            raise ProviderError(f"Lingva 未返回译文：{str(data)[:200]}")
        return str(out)

    # ---------------------------------------------------------- 国内云服务 --
    if provider == "baidu":
        appid, secret = _split_key(api_key, "APPID:密钥")
        salt = str(random.randint(100000, 999999999))
        sign = hashlib.md5(f"{appid}{text}{salt}{secret}".encode("utf-8")).hexdigest()
        form = {"q": text, "from": provider_lang("baidu", src, True),
                "to": provider_lang("baidu", dst), "appid": appid,
                "salt": salt, "sign": sign}
        data = _request(endpoint, method="POST", form=form, timeout=timeout)
        if not isinstance(data, dict):
            raise ProviderError("百度翻译返回格式异常")
        if data.get("error_code"):
            raise ProviderError(f"百度翻译错误 {data['error_code']}：{data.get('error_msg', '')}")
        rows = data.get("trans_result") or []
        out = "".join(str(r.get("dst", "")) for r in rows if isinstance(r, dict))
        if not out:
            raise ProviderError(f"百度翻译未返回译文：{str(data)[:200]}")
        return out

    if provider == "youdao":
        app_key, secret = _split_key(api_key, "应用ID:应用密钥")
        salt = str(uuid.uuid4())
        curtime = str(int(time.time()))
        # v3 签名：input = q 前 10 + 长度 + q 后 10（q 长度 > 20 时）
        inp = text if len(text) <= 20 else f"{text[:10]}{len(text)}{text[-10:]}"
        sign = hashlib.sha256(
            f"{app_key}{inp}{salt}{curtime}{secret}".encode("utf-8")).hexdigest()
        form = {"q": text, "from": provider_lang("youdao", src, True),
                "to": provider_lang("youdao", dst), "appKey": app_key,
                "salt": salt, "sign": sign, "signType": "v3", "curtime": curtime}
        data = _request(endpoint, method="POST", form=form, timeout=timeout)
        if not isinstance(data, dict):
            raise ProviderError("有道翻译返回格式异常")
        if str(data.get("errorCode", "0")) != "0":
            raise ProviderError(f"有道翻译错误 {data.get('errorCode')}：请检查应用ID/密钥与服务是否开通")
        tr = data.get("translation")
        if isinstance(tr, list) and tr:
            return "\n".join(str(x) for x in tr)
        raise ProviderError(f"有道翻译未返回译文：{str(data)[:200]}")

    if provider == "caiyun":
        token = (api_key or "").strip()
        if not token:
            raise ProviderError("请先在「设置 → 翻译」里填写彩云小译 Token")
        s = provider_lang("caiyun", src, True)
        d = provider_lang("caiyun", dst)
        trans_type = f"auto2{d}" if s == "auto" else f"{s}2{d}"
        payload = {"source": [text], "trans_type": trans_type,
                   "request_id": "mdflow-" + uuid.uuid4().hex[:12], "detect": True}
        data = _request(endpoint, method="POST", data=payload,
                        headers={"x-authorization": "token " + token}, timeout=timeout)
        tgt = data.get("target") if isinstance(data, dict) else None
        if isinstance(tgt, list) and tgt:
            return "".join(str(x) for x in tgt)
        raise ProviderError(f"彩云小译未返回译文：{str(data)[:200]}")

    if provider == "deepl":
        key = (api_key or "").strip()
        if not key:
            raise ProviderError("请先在「设置 → 翻译」里填写 DeepL Auth Key")
        payload: dict[str, Any] = {"text": [text], "target_lang": provider_lang("deepl", dst)}
        if src != "auto":
            payload["source_lang"] = provider_lang("deepl", src, True)
        data = _request(endpoint, method="POST", data=payload,
                        headers={"Authorization": "DeepL-Auth-Key " + key}, timeout=timeout)
        tr = data.get("translations") if isinstance(data, dict) else None
        if isinstance(tr, list) and tr and isinstance(tr[0], dict) and tr[0].get("text"):
            return str(tr[0]["text"])
        raise ProviderError(f"DeepL 未返回译文：{str(data)[:200]}")

    if provider == "azure":
        key, region = _split_key(api_key, "密钥:区域")
        params: dict[str, str] = {"api-version": "3.0", "to": provider_lang("azure", dst)}
        if src != "auto":
            params["from"] = provider_lang("azure", src, True)
        # Azure 要求 body 是 JSON 数组，且 Content-Type 带 charset
        body = json.dumps([{"Text": text}], ensure_ascii=False).encode("utf-8")
        data = _request(f"{endpoint}?{urllib.parse.urlencode(params)}", method="POST",
                        raw_body=body,
                        headers={"Ocp-Apim-Subscription-Key": key,
                                 "Ocp-Apim-Subscription-Region": region,
                                 "Content-Type": "application/json; charset=utf-8"},
                        timeout=timeout)
        if isinstance(data, list) and data and isinstance(data[0], dict):
            tr = data[0].get("translations") or []
            if tr and isinstance(tr[0], dict) and tr[0].get("text"):
                return str(tr[0]["text"])
        raise ProviderError(f"Azure 翻译未返回译文：{str(data)[:200]}")

    if provider == "custom":
        if not endpoint:
            raise ProviderError("请先在设置里填写自定义翻译服务的 endpoint")
        data = _request(endpoint, method="POST",
                        data={"q": text, "source": src, "target": dst, "api_key": api_key},
                        headers={"Authorization": f"Bearer {api_key}"} if api_key else None,
                        timeout=timeout)
        if isinstance(data, dict):
            for k in ("translatedText", "text", "result", "translation"):
                if data.get(k):
                    return str(data[k])
            tr = data.get("translations")
            if isinstance(tr, list) and tr and isinstance(tr[0], dict):
                return str(tr[0].get("translatedText", ""))
        raise ProviderError(f"自定义服务返回格式无法识别：{str(data)[:200]}")

    raise ProviderError(f"未知翻译服务：{provider}")


def translate(cfg: dict, payload: dict) -> dict:
    tcfg = cfg.get("translate", {})
    provider = (payload.get("provider") or tcfg.get("default_provider") or "mymemory").strip()
    prov_conf = (tcfg.get("providers") or {}).get(provider, {})
    endpoint = (payload.get("endpoint") or prov_conf.get("endpoint") or "").strip()
    api_key = (payload.get("api_key") or prov_conf.get("api_key") or "").strip()
    source = payload.get("source") or tcfg.get("source_lang") or "auto"
    target = payload.get("target") or tcfg.get("target_lang") or "zh-CN"
    timeout = int(payload.get("timeout") or tcfg.get("timeout") or 20)
    text = payload.get("text") or ""
    if not text.strip():
        raise ProviderError("待翻译内容为空")
    if not endpoint:
        known = next((p for p in TRANSLATE_PROVIDERS if p["id"] == provider), None)
        endpoint = known["endpoint"] if known else ""
    if not endpoint:
        raise ProviderError("该翻译服务没有配置 endpoint")
    _validate_lang(provider, source, target)

    # 保留 Markdown 结构：逐块翻译，块与块之间用原分隔符拼回
    parts = chunk_text(text, 450 if provider == "mymemory" else 1800)
    results = []
    for part in parts:
        results.append(_translate_one(part, provider, endpoint, api_key,
                                      source, target, timeout))
    sep = "\n" if text.count("\n") > 1 else ""
    return {
        "text": sep.join(results),
        "provider": provider, "source": source, "target": target,
        "chunks": len(parts), "characters": len(text),
    }


# -------------------------------------------------------------------- LLM --

SYSTEM_BASE = (
    "你是一位严谨的 Markdown 文档编辑。用户会给你一段 Markdown 文本，"
    "请只输出处理后的 Markdown 正文，不要输出解释、不要包裹在额外的代码围栏里、"
    "不要添加「以下是…」之类的开场白。保持原文语言与事实信息，不要编造内容。"
)

ACTION_PROMPTS: dict[str, str] = {
    "beautify": (
        "任务：格式美化。整理标题层级（# ## ###）、列表缩进、表格对齐、代码围栏语言标注、"
        "段落间空行与中英文间距；保留全部原始信息、链接与代码块内容，不改变措辞。"
    ),
    "polish": (
        "任务：润色。改善语句通顺度、消除啰嗦与重复、统一术语和标点；"
        "不改变结构、标题数量与代码块内容，不新增事实。"
    ),
    "rewrite": (
        "任务：重新撰写。在完整保留核心信息与逻辑顺序的前提下，用更清晰紧凑的表达重写；"
        "可以调整段落组织，但不得删减关键步骤、命令、参数与代码。"
    ),
    "portable": (
        "任务：把文本重写为「最大公约数」通用 Markdown，确保能被 GitHub / GitLab / Gitee / "
        "VuePress / VitePress / Obsidian / Typora / 语雀 / 微信公众号编辑器 / 常见静态博客正确渲染。\n"
        "硬性规则：\n"
        "1. 只用标准语法：ATX 标题（# 后带空格）、无序/有序列表、普通管道表格、围栏代码块（```语言）、"
        "行内代码、引用、粗体/斜体、普通链接与图片；\n"
        "2. 数学公式统一写成 $...$（行内）与 $$...$$（块级），不要使用 \\(...\\)、\\[...\\] 或平台私有公式语法；\n"
        "3. 流程图统一写成 ```mermaid 围栏 + flowchart TB/LR 语法；"
        "若原文是 Flowchart.js（st=>start: …）、PlantUML、WaveDrom 等私有语法，改写成等价 mermaid，"
        "无法等价改写时改为「有序步骤列表」并保留全部节点文字；\n"
        "4. 移除平台私有语法：Vue 组件标签、::: 容器、frontmatter 里的非标准字段、"
        "HTML 内嵌表单与内联样式/脚本、自定义指令、短代码；确需保留的 HTML 尽量改成标准 Markdown；\n"
        "5. 代码块必须标注语言（json/yaml/xml/html/css/js/ts/python/c/cpp/csharp/java/php/rust/go/bash/sql 等之一）；\n"
        "6. 表格避免使用单元格内换行、合并单元格与 HTML 标签；\n"
        "7. 保留原文所有链接 URL、命令、参数、数值与专有名词。\n"
        "输出重写后的完整 Markdown 正文。"
    ),
    "summarize": "任务：生成摘要。用 3-8 条要点概括核心内容，输出为 Markdown 无序列表，末尾可加一句话总结。",
    "custom": "",
}

ACTION_NAMES = {a["id"]: a["name"] for a in AI_ACTIONS}


def build_messages(action: str, text: str, custom_instruction: str = "") -> list[dict]:
    instr = ACTION_PROMPTS.get(action, "")
    if action == "custom":
        instr = (custom_instruction or "").strip() or "请按你的理解优化这段 Markdown，并只输出 Markdown 正文。"
    system = SYSTEM_BASE + "\n\n" + instr
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": text},
    ]


def _openai_chat(profile: dict, messages: list[dict], timeout: int) -> str:
    base = (profile.get("base_url") or "").rstrip("/")
    if not base:
        raise ProviderError("请填写 API 地址（base_url）")
    url = base + "/chat/completions" if not base.endswith("/chat/completions") else base
    key = (profile.get("api_key") or "").strip()
    if profile.get("need_key") and not key:
        raise ProviderError(f"「{profile.get('name') or '该云服务'}」需要 API Key，"
                            "请在「设置 → AI / LLM」里选中它、填写 Key 并保存")
    payload = {
        "model": profile.get("model") or "gpt-4o-mini",
        "messages": messages,
        "temperature": float(profile.get("temperature") or 0.3),
        "stream": False,
    }
    data = _request(url, method="POST", data=payload,
                    headers={"Authorization": f"Bearer {key}"} if key else None,
                    timeout=timeout)
    try:
        content = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise ProviderError(f"响应格式不是 OpenAI 兼容格式：{str(data)[:300]}") from exc
    return _clean_llm_output(str(content))


def _anthropic_chat(profile: dict, messages: list[dict], timeout: int) -> str:
    base = (profile.get("base_url") or "https://api.anthropic.com").rstrip("/")
    url = base + "/v1/messages" if not base.endswith("/v1/messages") else base
    key = (profile.get("api_key") or "").strip()
    if not key:
        raise ProviderError("Anthropic 兼容接口需要 API Key")
    system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
    user = [m for m in messages if m["role"] != "system"]
    payload = {"model": profile.get("model") or "claude-3-5-haiku-latest",
               "max_tokens": 8192, "messages": user}
    if system:
        payload["system"] = system
    data = _request(url, method="POST", data=payload,
                    headers={"x-api-key": key, "anthropic-version": "2023-06-01"},
                    timeout=timeout)
    try:
        blocks = data["content"]
        content = "".join(b.get("text", "") for b in blocks if isinstance(b, dict))
    except (KeyError, TypeError) as exc:
        raise ProviderError(f"响应格式不是 Anthropic 兼容格式：{str(data)[:300]}") from exc
    return _clean_llm_output(content)


def _clean_llm_output(text: str) -> str:
    """去掉模型偶尔添加的整段 ```markdown ... ``` 包裹。"""
    t = text.strip()
    if t.startswith("```") and t.endswith("```"):
        lines = t.splitlines()
        if lines and lines[0].strip().startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        t = "\n".join(lines).strip()
    return t


def llm_complete(cfg: dict, payload: dict) -> dict:
    lcfg = cfg.get("llm", {})
    profiles = lcfg.get("profiles") or {}
    pid = (payload.get("profile") or lcfg.get("active_profile") or "").strip()
    if pid.startswith("__inline__"):
        profile = payload.get("inline_profile") or {}
    else:
        profile = profiles.get(pid)
    if not profile:
        raise ProviderError(f"找不到 LLM 配置「{pid}」，请先在设置里新增并保存")
    text = payload.get("text") or ""
    if not text.strip():
        raise ProviderError("待处理内容为空")
    action = (payload.get("action") or "beautify").strip()
    custom = (payload.get("instruction") or lcfg.get("custom_instruction") or "").strip()
    messages = build_messages(action, text, custom)
    timeout = int(payload.get("timeout") or lcfg.get("timeout") or 120)
    ptype = (profile.get("type") or "openai").strip()
    if ptype == "anthropic":
        result = _anthropic_chat(profile, messages, timeout)
    else:
        result = _openai_chat(profile, messages, timeout)
    return {"text": result, "action": action, "action_name": ACTION_NAMES.get(action, action),
            "profile": pid, "model": profile.get("model", ""), "characters": len(text)}


def llm_test(cfg: dict, payload: dict) -> dict:
    lcfg = cfg.get("llm", {})
    profiles = lcfg.get("profiles") or {}
    profile = payload.get("inline_profile") if payload.get("profile", "").startswith("__inline__") \
        else profiles.get(payload.get("profile") or lcfg.get("active_profile"))
    if not profile:
        raise ProviderError("找不到 LLM 配置")
    timeout = min(int(payload.get("timeout") or lcfg.get("timeout") or 120), 30)
    messages = [{"role": "system", "content": "你是一个连通性测试助手，只回复 OK。"},
                {"role": "user", "content": "ping"}]
    ptype = (profile.get("type") or "openai").strip()
    out = _anthropic_chat(profile, messages, timeout) if ptype == "anthropic" \
        else _openai_chat(profile, messages, timeout)
    return {"ok": True, "reply": out[:120], "model": profile.get("model", ""),
            "base_url": profile.get("base_url", "")}


def provider_catalog() -> dict:
    return {"translate": TRANSLATE_PROVIDERS, "actions": AI_ACTIONS,
            "languages": LANGUAGES, "llm_presets": LLM_PRESETS}
