<div align="center">

# MdFlow · 墨流笔记

**笔记仍是文件，树仍是目录。**

一个用 Python + 原生 HTML/CSS/JS 写的本地 Markdown 笔记系统，
数据目录与 **VNote**、**LearnData** 直接互迁。

[![Python](https://img.shields.io/badge/Python-3.9%2B-blue)](https://www.python.org/)
[![License](https://img.shields.io/badge/License-MIT-green)](LICENSE)
![Deps](https://img.shields.io/badge/dependencies-0-orange)
[中文](README.md) · [English](README.en.md) 

</div>

---

## 为什么是 MdFlow

VNote 的 `data/`、LearnData 的 `src/`、MdFlow 的 `data/`，本质都是**一棵纯 `.md` 目录树**。
MdFlow 不引入数据库、不改写文件、不加专有格式：分类/标签等附加信息放在 `.mdflow/meta.json`
（点开头、不含 `.md`，VuePress 和 VNote 都会自动忽略）。因此三者之间迁移就是「按树拷 `.md`」，
不需要导出/导入向导，也不会丢目录结构。

它同时补齐了纯文本笔记在网页端常见的短板：公式、流程图、代码高亮、内嵌表单、
翻译与 AI 处理，并且默认**打开即预览、点击才编辑**。

## 功能一览

| # | 能力 | 实现 |
| --- | --- | --- |
| 1 | 默认预览，点击编辑 | 打开笔记直接渲染；「✎ 编辑」/「◈ 图表」/ 双击正文 / `Ctrl+E` 进入源码；`Ctrl+S` 保存 |
| 2 | 简洁美观 + 多主题 | 三栏布局、目录树、TOC、14 套明暗主题（宣纸、GitHub、Nord、Gruvbox、Catppuccin…），即时切换并持久化 |
| 3 | 广泛渲染 | KaTeX 公式（`$…$` / `$$…$$` / `\(…\)` / `\[…\]`）、Mermaid 流程图/时序图、HTML 内嵌表单、highlight.js Common + 40 种额外语言、JSON/YAML/XML/TOML 等格式高亮 |
| 4 | 智能导入 | 单文件 / 整目录递归导入，保持原树；可设目标路径、类别、冲突策略、忽略规则；自动识别 VNote / LearnData / MdFlow 目录并过滤 `vx_*`、`.vuepress` 等 |
| 5 | 多翻译源 | 10 个内置源：免费免 Key 的 MyMemory / Google gtx / LibreTranslate / Lingva，国内的**百度翻译、有道智云、彩云小译**，DeepL、微软 Azure，以及自定义 HTTP；源/目标语言**下拉点选**（24 种）；选中内容或整篇；长文本自动分块；后端代理避免 CORS |
| 6 | 多 LLM | 13 个内置配置下拉直接可选：**阿里云百炼（通义千问）、腾讯混元、百度千帆（文心）、火山方舟（豆包）、硅基流动**、DeepSeek / Kimi / 智谱 / OpenAI，以及 Ollama / LM Studio / vLLM / llama.cpp 本地部署；另支持 Anthropic 兼容；动作：格式美化、润色、重新撰写、通用 Markdown 重写、摘要、自定义指令 |
| 7 | 配置持久化 | 主题、数据目录、端口、代理、翻译源、LLM 配置、导入规则全部写入 `config.json`，启动自动载入；API Key 前端掩码显示 |
| 8 | HTTP 代理 | 「设置 → 常规」可开关并自定义 IP / 端口，默认 `127.0.0.1:7890`；Ollama 等本机服务自动直连，不走代理 |
| 9 | 代码块折叠 | 渲染后的每个代码块右上角有「折叠 / 展开」，切换主题重渲染后仍保持折叠状态 |
| 10 | 快捷键 | F1 / `Ctrl+/` 打开完整清单；编辑模式支持加粗、斜体、行内代码、链接、列表、引用、`Ctrl+Enter` 保存回预览等，详见「快捷键」章节 |
| 11 | 可发布 | 完整测试套件、MIT 许可、中英文 README、GitHub/Gitee 发布指南与命令见 [PUBLISH.md](PUBLISH.md) |

## 快速开始

要求：**Python 3.9+**（零第三方依赖）。前端渲染库默认走 CDN，首次使用需联网；
离线方案见「完全离线」。

```bash
# 方式 1：直接运行（推荐）
cd mdflow
python -m mdflow                       # Windows 也可双击 scripts/start.bat
# 浏览器自动打开 http://127.0.0.1:8765/

# 方式 2：指定数据目录（可直接指向 VNote / LearnData 的笔记目录）
python -m mdflow --vault "F:/package/VNote-4.16.1-win64/data"
python -m mdflow --vault "F:/project/LearnData/src" --port 9000

# 方式 3：安装为命令
pip install -e .
mdflow --no-browser
```

首次启动会生成 `config.json` 和 `data/`。点左侧「载入示例笔记」可立刻看到公式、
图表、代码高亮、内嵌表单的效果。

> 常用键：`Ctrl+S` 保存、`Ctrl+E` 预览⇄编辑、`Ctrl+K` 搜索、`F1` 查看全部快捷键
> （完整清单见下文「快捷键」章节）。

## 数据目录约定（三者兼容）

```
MdFlow  data/                 VNote  data/              LearnData  src/
├── 下载工具/                  ├── 下载工具/               ├── 下载工具/
│   ├── a.md                  │   ├── a.md                │   ├── a.md
│   └── 爬虫脚本/b.md         │   └── 爬虫脚本/b.md       │   └── 爬虫脚本/b.md
├── 网址导航/工具.md          ├── 网址导航/工具.md        ├── 网址导航/工具.md
├── vx_assets/    (忽略)     ├── vx_assets/  (VNote 生成) ├── .vuepress/  (LearnData 配置)
├── vx_notebook/  (忽略)     └── vx_notebook/(VNote 生成) └── node_modules/(忽略)
└── .mdflow/meta.json        ← 只有这里有元数据，且不含 .md
```

规则：

- **只搬 `.md`**（可配置 `.markdown` / `.mdown` / `.txt`），其它文件一律不动。
- **目录层级、文件名（含中文、空格、多重点号）原样保留**，大小写不改写。
- 元数据文件在 `.mdflow/` 下，没有 `.md`，不会被 VuePress / VNote 当成笔记。
- 默认不删除目标目录里的任何文件，除非迁移脚本显式加 `--delete-extra`。

### 用导入向导（图形界面）

「＋ 导入」→ 两种来源：

1. **本地路径**：填 `F:\...\data` 或一个 `.md` 文件，勾「递归子目录」，可选保留原一级目录名；
2. **浏览器选择**：选多个文件，或用「选择文件夹」递归上传（保留 `webkitRelativePath`）。

然后设置：**存放到数据目录下的路径**（如 `notes/2026`）、**类别**（留空则按一级目录自动推断）、
**同名策略**（跳过 / 覆盖 / 自动改名）、**忽略目录**。先「① 预览」看到逐条
`源 → 目标` 清单和识别提示（"检测到 VNote 数据目录…"），再「② 确认导入」。

### 用迁移脚本（命令行，三者互迁）

```bash
# VNote → LearnData（就是之前那个脚本，参数化后通用）
python scripts/migrate.py --src "F:/package/VNote-4.16.1-win64/data" \
                          --dst "F:/project/LearnData/src" --dry-run
python scripts/migrate.py --src "F:/package/VNote-4.16.1-win64/data" \
                          --dst "F:/project/LearnData/src" --mode overwrite

# LearnData → MdFlow
python scripts/migrate.py --src "F:/project/LearnData/src" --dst "./data"

# MdFlow → VNote（反向）
python scripts/migrate.py --src "./data" --dst "F:/package/VNote-4.16.1-win64/data"

# 需要把中文目录翻成英文缩写时，给一张映射表
python scripts/migrate.py --src ... --dst ... --path-map map.json --strip-space
```

`map.json` 形如 `{"下载工具": "download", "网址导航": "nav"}`，键是**单个路径段**。
默认留空即直接保留中文路径——VuePress / VitePress 都支持中文目录，无需翻译。

> 图片注意：VNote 的图片在 `vx_assets/<UUID>/` 下，按「只搬 .md」的规则不会跟过去，
> 笔记里的相对图片引用在网页端会显示不出图。需要保图时请另行拷贝图片并修正链接。

## 渲染能力

- **公式**：KaTeX auto-render，设置里可选 `全部 / 仅 $…$ / 仅 \(…\)`；`$HOME` 这类正文需写成 `\$HOME`。
- **图表**：` ```mermaid ` 围栏（`flowchart TB`、`sequenceDiagram` 等）。VNote 的 Flowchart.js
  （` ```flow ` + `st=>start:`）、PlantUML 等私有语法不会渲染，可用「✦ AI → 通用 Markdown 重写」转换。
- **HTML 内嵌表单**：默认允许 `form/input/select/textarea/button/fieldset/details`，
  但清除 `<script>` 与 `on*` 事件；预览里的表单提交会被拦截提示。设置里可关闭或显式允许内嵌脚本（仅本地可信笔记）。
- **代码块折叠**：渲染后的每个 `<pre>` 都会套一层容器，右上角有「折叠 / 展开」按钮；折叠后显示语言与行数，再点即展开。折叠状态按当前笔记记忆，切换主题重渲染也不会丢。
- **代码高亮**：highlight.js Common 包（C/C++、C#、Java、JS/TS、Python、PHP、Rust、Go、HTML、CSS、
  JSON、YAML、XML、SQL、Bash…）外加按需加载 40 种（Kotlin、Swift、Scala、Dart、Lua、PowerShell、
  Zig、Julia、LaTeX、Dockerfile、Nginx、GraphQL…）。未注册语言会退化为纯文本代码块，不会报错。
- **安全**：所有渲染结果经 DOMPurify 净化；`data/` 之外的路径被后端拒绝（防目录穿越）；
  服务默认只监听 `127.0.0.1`，可设访问令牌。

### 完全离线

```bash
python scripts/fetch_vendor.py            # 下载 marked / DOMPurify / hljs / KaTeX / mermaid 及字体、语言包
python scripts/fetch_vendor.py --mirror https://unpkg.com   # 换镜像
```

下载后到「设置 → 渲染 → 渲染资源来源」选「仅本地 vendor」。
`web/vendor/` 体积较大，已被 `.gitignore` 忽略，不进仓库。

## 翻译

「文/A 翻译」→ 选服务、从**下拉框**点选源/目标语言、切换处理范围 → 处理**选中文字**（没有选中则整篇）→ 结果弹窗，
可**复制 / 替换选中内容 / 替换整篇 / 另存为新笔记**。长文本自动按段落分块再拼回。

| 服务 | 是否需要凭证 | 说明 |
| --- | --- | --- |
| MyMemory | 否 | 免费匿名额度，默认源 |
| Google Translate (gtx) | 否 | 公共端点，非官方契约，可能限流 |
| LibreTranslate | 可选 | 开源可自托管，公共实例可能需 Key |
| Lingva | 否 | 开源翻译代理，实例地址可替换 |
| **百度翻译** | 是 `APPID:密钥` | 国内；MD5 签名由后端自动计算，标准版有免费额度 |
| **有道智云翻译** | 是 `应用ID:应用密钥` | 国内；v3 SHA256 签名与长文本 `input` 规则自动处理 |
| **彩云小译** | 是 `Token` | 国内；新用户 100 万字免费额度，中英日韩互译质量好 |
| DeepL | 是 `Auth Key` | 免费版 endpoint，Pro 用户在设置里换成 `api.deepl.com` |
| 微软 Azure 翻译 | 是 `密钥:区域` | 国内可把 endpoint 换成世纪互联地址 |
| 自定义 HTTP | 可选 | POST `{q,source,target,api_key}`，返回 `{translatedText}` |

复合凭证统一填在设置里对应服务的「API Key」输入框，用英文冒号 `:` 分隔，**不新增字段、不改界面布局**；
签名全部在本机后端算好，Key 不进前端网络面板。语言下拉共 24 种，源语言额外支持「自动检测」，
内部统一用标准语言码，再按各服务的方言自动映射（如 `zh-CN` → 百度 `zh` / 有道 `zh-CHS` / Azure `zh-Hans`）。
不支持的组合（如 DeepL 目标语言不在支持列表、彩云小译非中文互译）会提前给出明确提示，而不是丢一团 HTTP 错误。

所有请求由 Python 后端代理发出，浏览器不受 CORS 限制；endpoint 与 Key 在设置里逐项配置。

## AI / LLM

「⚙ 设置 → AI / LLM」填三项即可：**base_url + API Key + model**，点「测试连接」验证。
「当前配置」下拉里已经内置 **13 个配置**，选中云服务、填好 Key 保存即可用，不再只有 Ollama：

- 国内平台：**阿里云百炼 / 通义千问**（`dashscope.aliyuncs.com/compatible-mode/v1`）、
  **腾讯混元**（`api.hunyuan.cloud.tencent.com/v1`）、**百度千帆 / 文心**（`qianfan.baidubce.com/v2`）、
  **火山方舟 / 豆包**（`ark.cn-beijing.volces.com/api/v3`）、**硅基流动 SiliconFlow**（`api.siliconflow.cn/v1`）
- 其它云端：OpenAI、DeepSeek、Moonshot/Kimi、智谱 GLM
- 本地部署：Ollama / LM Studio / vLLM / llama.cpp server（Key 留空即可，且始终直连不走代理）

「一键填入预设」还能快速新建任意 OpenAI 兼容配置。它们都提供 `/chat/completions`；
模型标识会随平台迭代，直接在「模型名」里改成控制台里的值即可，无需改代码。
云服务若漏填 Key，会明确提示「请在设置里选中它、填写 Key 并保存」，不会只报一句鉴权失败。

| 动作 | 用途 |
| --- | --- |
| 格式美化 | 整理标题层级、列表、表格、代码块与空行，不改措辞 |
| 润色 | 改善措辞与流畅度，不改结构 |
| 重新撰写 | 保留核心信息的前提下重写表达 |
| **通用 Markdown 重写** | 改写为「最大公约数」Markdown：统一 `$…$` 公式、` ```mermaid ` 流程图、移除平台私有语法与内嵌 HTML、代码块标注语言，兼容 GitHub/GitLab/Gitee/VuePress/VitePress/Obsidian/Typora/语雀/微信公众号编辑器 |
| 生成摘要 | 3–8 条要点 |
| 自定义指令 | 用你写的指令处理 |

结果不会自动写回，需确认替换/复制/另存。Key 只存在本机 `config.json`，GET 配置时以 `********` 掩码返回。

## 快捷键

按 **F1** 或 `Ctrl+/` 打开完整清单（「设置 → 关于」里也有同一份表），弹窗打开时其余快捷键自动让位。

| 全局 | |
| --- | --- |
| `Ctrl+S` / `Ctrl+E` / `Ctrl+P` | 保存 / 预览⇄编辑 / 回预览 |
| `Ctrl+K` / `Ctrl+,` | 聚焦全站搜索 / 打开设置 |
| `Alt+N` / `Alt+I` | 新建笔记 / 导入笔记 |
| `F1` / `Ctrl+/` / `Esc` | 快捷键帮助 / 关闭弹窗 |

| 源码编辑模式 | |
| --- | --- |
| `Ctrl+B` / `Ctrl+I` / ``Ctrl+` `` | 加粗 / 斜体 / 行内代码（自动包裹选中文字） |
| `Ctrl+Shift+K` | 插入链接 `[文字](https://example.com)`，光标直接落在 URL 上 |
| `Ctrl+Shift+7` / `8` / `9` | 选中行转有序列表 / 无序列表 / 引用（再按一次取消） |
| `Ctrl+Enter` | 保存并回到预览 |
| `Tab` | 插入两个空格缩进 |

浏览器保留键（`Ctrl+T` / `Ctrl+N` / `Ctrl+L` / `Ctrl+W` / F5 等）一律不抢；
编辑类快捷键只在光标位于源码编辑器时生效，不会干扰设置面板里的输入。

## 配置

`config.json`（首次启动自动生成，已 gitignore）主要字段：

```jsonc
{
  "vault": "",                      // 空 = 项目下 data/；可指向 VNote data 或 LearnData src
  "server": { "host": "127.0.0.1", "port": 8765, "token": "", "open_browser": true },
  "ui":     { "theme": "xuanzhi", "font_size": 16, "default_mode": "preview" },
  "network": { "proxy": { "enabled": false, "host": "127.0.0.1", "port": 7890 } },
  "render": { "source": "auto", "math_delimiters": "all", "allow_html_forms": true, "allow_inline_script": false },
  "translate": { "default_provider": "mymemory", "target_lang": "zh-CN", "providers": { ... } },
  "llm":    { "active_profile": "ollama", "profiles": { ...13 个内置配置 }, "timeout": 120 },
  "import": { "ignore_dirs": [...], "conflict": "skip", "keep_top_dir": true, "path_map": {} }
}
```

启动即载入；设置面板保存后立即写盘。修改 `server.host/port` 需重启程序。
参考模板见 `config.example.json`。

## 项目结构

```
mdflow/
├── mdflow/
│   ├── app.py          # 标准库 HTTP Server + REST API + 静态资源
│   ├── vault.py        # 笔记仓库：树 / CRUD / 导入 / 元数据 / 搜索 / 备份
│   ├── config.py       # 配置加载、深合并、密钥掩码、持久化
│   ├── providers.py    # 翻译 + LLM 适配（urllib，零依赖）
│   ├── server.py       # CLI 启动
│   └── web/            # index.html / app.js / style.css / themes.css
├── scripts/
│   ├── migrate.py      # 三者笔记互迁（只搬 .md）
│   ├── fetch_vendor.py # 离线渲染资源下载
│   └── start.bat / start.sh
├── examples/示例笔记/  # 公式、图表、多语言代码、内嵌表单示例
├── tests/              # 186 项单元 / 集成 / 真实浏览器 E2E / 静态检查
├── PUBLISH.md / PUBLISH.en.md   # GitHub + Gitee 发布流程与命令
├── TEST_REPORT.md      # 测试报告
└── config.example.json
```

## 测试

```bash
cd mdflow
PYTHONPATH=. python -m unittest discover -s tests -v
# 或： python -m pytest tests -v  （可选装 pytest）
```

**186 项测试全部通过**（含 19 项真实 Chromium E2E，详见 [TEST_REPORT.md](TEST_REPORT.md)）：配置持久化与密钥掩码、
路径穿越防护、笔记 CRUD 与乐观锁、目录树排序、VNote/LearnData 导入兼容、冲突策略、
浏览器上传导入、搜索、备份 zip、REST API 全端点（真实本地 HTTP 服务）、鉴权、
翻译与 LLM 适配（网络全部 mock）、**国内翻译签名 / 语言映射 / 代理直连规则 / 云 LLM 缺 Key 提示**、
迁移脚本 CLI、端到端 VNote→MdFlow→LearnData 往返、文档链接与示例配置一致性、
前端 JS 语法与 DOM 引用静态检查，以及真实浏览器里的弹窗显隐、代码块折叠、语言下拉、设置项与快捷键交互。

> 未覆盖：真实浏览器里的 KaTeX/Mermaid **视觉出图效果**与真实翻译/LLM 网络调用（E2E 跑在离线模式并拦截 CDN）。
> 本地验收清单见 TEST_REPORT.md 末尾。

## 常见问题

**Q：公式/图表没渲染？** 确认 CDN 可访问，或运行 `fetch_vendor.py` 后切「仅本地 vendor」；
公式分隔符在「设置 → 渲染」；流程图必须是 ` ```mermaid ` 围栏。

**Q：中文目录会不会出问题？** 不会。VuePress/VitePress 支持中文路径；MdFlow 原样保留。
只有托管环境对中文 URL 不友好时，才用 `--path-map` 或设置里的映射表翻译。

**Q：端口被占用？** `python -m mdflow --port 9000`。

**Q：开了代理后 Ollama 连不上？** 不会。`127.0.0.1` / `localhost` 等本机地址永远直连；
只有云端翻译和云 LLM 才会走「设置 → 常规」里的代理，且默认关闭。

**Q：百度/有道的 Key 怎么填？** 在「设置 → 翻译」对应服务的「API Key」里按输入框下方提示填
`APPID:密钥` 或 `应用ID:应用密钥`（英文冒号分隔），签名由后端算；填完点「保存设置」。

**Q：改了 API Key 却没生效？** 设置里填完后点「保存设置」；本地模型确认服务已启动、
`base_url` 带 `/v1`、模型名与 `ollama list` 中的一致。

**Q：图片不显示？** 见上文「图片注意」。MdFlow 只搬 `.md`。

**Q：`SD-NSFW .md` 这种文件名？** `.md` 前带空格会生成带 `%20` 的 URL，
可用 `--strip-space` 或设置里的「去掉文件名首尾空格」规范化。

**Q：解压整合包后中文目录/文件名乱码？** 发布 zip 已用 UTF-8 文件名标记打包，
请用 7-Zip、WinRAR 或 Windows 10 及以上自带解压；很老的解压工具可能不识别该标记。
项目本身不改写任何中文路径，乱码只可能来自解压环节。

**Q：启动后弹出一个空的「标题」框，ESC 和右上角 X 都关不掉？** 这是早期整合包的样式优先级问题：
`.modal-backdrop` 的 `display:grid` 压过了 HTML 的 `hidden` 属性，导致弹窗、编辑器占位符和欢迎页同时显示，
而初始状态下 X 还没绑定事件。本整合包已修复（全局 `[hidden]{display:none!important}` + 关闭按钮兜底绑定
+ ESC 按实际可见性判断），并有真实浏览器回归测试。若你手上是旧包，重新解压覆盖即可；
最小改动只需替换 `mdflow/web/style.css` 与 `mdflow/web/app.js` 两个文件。

## 许可与贡献

MIT，见 [LICENSE](LICENSE)。欢迎 Issue / PR，见 [CONTRIBUTING.md](CONTRIBUTING.md)。
发布到 GitHub / Gitee 的完整命令见 [PUBLISH.md](PUBLISH.md)（[English](PUBLISH.en.md)）。
