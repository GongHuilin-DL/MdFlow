# Contributing · 贡献指南

感谢你愿意让 MdFlow 变好一点。这个项目刻意保持**零第三方运行时依赖**，
所以贡献前请先读这一节的设计底线。

## 设计底线（提 PR 前请确认）

1. **笔记就是 `.md` 文件，目录就是分类树。** 不引入数据库、不改写文件、不加专有格式；
   附加元数据只放 `.mdflow/meta.json`（点开头、不含 `.md`，VuePress/VNote 会忽略）。
2. **后端只用 Python 标准库**（`http.server`、`urllib`、`pathlib`、`json`…）。
   需要新功能时优先想办法用标准库实现，而不是加 `requirements.txt`。
3. **前端是原生 HTML/CSS/JS，没有构建步骤。** 不要引入 npm、Vite、React 或打包流程；
   改完 `app.js` 直接刷新浏览器就能看到。
4. **兼容性优先于炫技。** 任何改动都不能破坏与 VNote `data/`、LearnData `src/` 的目录互迁，
   尤其不要改写中文目录名、文件名大小写、多重点号（如 `crawler.py.md`）。
5. **外部服务一律经后端代理发出。** 浏览器直连会有 CORS 问题，也会把 Key 暴露在前端。

## 本地开发环境

```bash
git clone https://github.com/YOUR_GITHUB_ID/mdflow.git
cd mdflow
python -m mdflow --no-browser --port 8799 --vault ./dev-notes
# 浏览器打开 http://127.0.0.1:8799/
```

要求 Python 3.9+。可选装 `pytest` 跑测试，但不装也能跑（用 `unittest`）。
前端语法检查需要 Node.js（仅 `node --check`，不装也能开发，CI 会跑）。
真实浏览器 E2E 需要 `pip install playwright` 且系统有 Chromium/Chrome（可用
`MDFLOW_CHROME` 环境变量指定路径）；两者缺一，该模块自动跳过，**运行时依然零第三方依赖**。

## 每次改动后必跑

```bash
PYTHONPATH=. python -m unittest discover -s tests -v     # 必须全绿
python -W error::SyntaxWarning -m compileall -q mdflow scripts tests
node --check mdflow/web/app.js
git status --short                                       # 确认 config.json / data/ 没被带上
```

`config.json`、`data/`、`mdflow/web/vendor/`、`__pycache__/` 已被 `.gitignore` 排除，
**不要**用 `git add -f` 强行加入。

## 测试怎么写

测试在 `tests/`，按模块分工：

| 文件 | 负责 |
| --- | --- |
| `test_config.py` | 配置深合并、密钥掩码、持久化 |
| `test_vault.py` | 路径安全、CRUD、树、导入兼容、冲突策略 |
| `test_providers.py` | 翻译 / LLM 适配（**外部网络一律 `unittest.mock.patch`**） |
| `test_api.py` | 启动真实本地 HTTP 服务，打全部 REST 端点 |
| `test_migrate.py` | 迁移脚本 CLI |
| `test_integration.py` | 三方目录往返、配置往返、示例覆盖 |
| `test_frontend.py` | JS 语法、DOM id 引用、主题、静态资源一致性、`[hidden]` 与弹窗关闭逻辑 |
| `test_docs.py` | 文档链接、必需文件、密钥泄漏、gitignore 覆盖、示例配置与 DEFAULTS 一致性 |
| `test_services_ext.py` | 国内翻译签名（百度 MD5 / 有道 v3 SHA256）、语言映射、代理与本机直连、国内云 LLM 预设 |
| `test_browser_ui.py` | **真实 Chromium E2E**（可选）：弹窗显隐、ESC/X/遮罩关闭、预览⇄编辑切换。未装 `playwright` 或浏览器不可用会自动跳过，不影响其余用例全绿 |

约定：

- 不产生真实网络请求、不写用户真实目录；临时目录一律 `tempfile.TemporaryDirectory()`。
- 新增中文/空格/嵌套路径时，补一条对应的兼容用例（这是最容易回归的地方）。
- 新增前端 `$("#id")` 引用时，确保 id 出现在 `index.html` 或动态模板里，`test_frontend.py` 会检查。
- **别让组件类覆盖 `hidden` 属性**：给带 `hidden` 的元素写 `display` 前，确认
  `[hidden]{display:none!important}` 仍在 `style.css` 顶部，且关闭按钮有兜底绑定；
  `test_browser_ui.py` 专门抓「启动冒出空弹窗且 ESC/X 关不掉」这类回归。
- 新增或改名文档时，`test_docs.py` 会校验 README/PUBLISH 里的相对链接是否都能解析。
- **加翻译源**：`config.py` 的 `TRANSLATE_PROVIDERS` 加条目（endpoint + hint，复合 Key 写 `A:B`），`providers.py` 的 `_translate_one` 加分支，并在 `LANGUAGES` 里补该服务特有的语言码字段；改完从 `DEFAULTS` 重新生成 `config.example.json`，`test_docs.py` 会检查两边一致。
- **加快捷键**：只改 `app.js` 顶部的 `SHORTCUTS` 与键盘分支；F1 帮助弹窗和「设置 → 关于」共用 `shortcutTableHtml()`，别复制第二份清单。浏览器保留键不要抢。

## 常见扩展点

**加一套主题**：在 `mdflow/config.py` 的 `THEMES` 加一项，
在 `mdflow/web/themes.css` 加一段 `html[data-theme="xxx"] { --bg: …; }`。
`test_frontend.py` 会检查两边一致，别只改一处。

**加一个翻译源**：在 `config.py` 的 `TRANSLATE_PROVIDERS` 加条目（含 `endpoint`/`hint`），
在 `mdflow/providers.py` 的 `_translate_one` 加分支，并在 `test_providers.py` 用 mock 补一条用例。
返回体统一解析 `translatedText` / `text` / `result` / `translation` 之一。

**加一个 LLM 预设**：只改 `config.py` 的 `LLM_PRESETS`，无需动代码——设置面板会列出供一键填入。
新接口类型（非 OpenAI/Anthropic 兼容）才需要动 `providers.py`。

**加一个 AI 动作**：在 `config.py` 的 `AI_ACTIONS` 加一条，在 `providers.py` 的 `ACTION_PROMPTS`
写清楚「只输出 Markdown 正文、不编造事实」的指令，并补 `build_messages` 测试。

**加一个导入忽略目录**：改 `config.py` 的 `DEFAULTS["import"]["ignore_dirs"]`，
同时在 `scripts/migrate.py` 的 `IGNORE_DIRS` 保持同步（两处是独立的，别漏）。

## 提交与 PR

- Commit message 用 Conventional Commits：`feat:` / `fix:` / `docs:` / `test:` / `refactor:` / `chore:`。
- 一个 PR 只做一件事；涉及数据目录结构的改动，务必在描述里说明对 VNote / LearnData 的影响。
- PR 描述里贴上 `python -m unittest discover -s tests -v` 的结果摘要。
- 不要提交 `config.json`、真实笔记、API Key、截图里的个人信息。

## 发布

维护者发布流程见 [PUBLISH.md](PUBLISH.md)（[English](PUBLISH.en.md)）：
替换 3 个占位符 → 跑测试 → `git init` + 初次 commit → GitHub CLI 或纯 git 推送 → Gitee 导入/双 remote → 打 `v1.0.0` tag → 建 Release。

## 行为准则

讨论以解决问题为准，对事不对人。中英文提问都欢迎。
安全漏洞（路径穿越、净化绕过、Key 泄漏）请**先私下联系维护者**，不要直接开公开 Issue。
