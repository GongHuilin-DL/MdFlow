# Changelog · 更新日志

All notable changes to MdFlow are documented here.
本项目所有重要变更记录于此。格式参考 [Keep a Changelog](https://keepachangelog.com/)，版本号遵循 [Semantic Versioning](https://semver.org/)。

---

## [1.0.0] - 2026-12-09

首发版本 / Initial release.

### Added · 新增

- **预览优先的阅读体验 / Preview-first reading**
  打开笔记即渲染；编辑按钮、双击正文、`Ctrl+E` 进入 Markdown 源码；`Ctrl+S` 保存、`Ctrl+P` 回预览。
- **14 套明暗主题 / 14 themes**
  宣纸、素白、GitHub Light/Dark、旧书、护眼绿、樱、Solarized、极夜、Nord、Gruvbox、Catppuccin、深海蓝；切换即时生效并写入配置。
- **广泛渲染 / Broad rendering**
  KaTeX 公式（`$…$` / `$$…$$` / `\(…\)` / `\[…\]` 三种分隔符可配）、Mermaid 流程图与时序图、
  HTML 内嵌表单（默认净化脚本与 `on*` 属性）、highlight.js Common + 40 种额外语言、JSON/YAML/XML/TOML 等格式高亮。
- **智能导入 / Smart import**
  单文件或递归目录导入，保持原目录树；可设目标路径、类别、冲突策略（跳过/覆盖/自动改名）、忽略目录；
  自动识别 VNote / LearnData / MdFlow 数据目录并提供友好提示；支持浏览器文件夹上传（`webkitdirectory`）。
- **三方互迁 / Three-way migration**
  `scripts/migrate.py` 实现 MdFlow ↔ VNote ↔ LearnData 按树搬 `.md`，默认不删除任何目标文件，
  支持 `--dry-run`、`--path-map`、`--strip-space`。
- **10 个翻译源 / Translation providers**
  免 Key 的 MyMemory / Google gtx / LibreTranslate / Lingva，国内的**百度翻译、有道智云、彩云小译**，
  DeepL、微软 Azure 与自定义 HTTP；复合凭证统一填 `APPID:密钥`，MD5 / SHA256 v3 签名由后端计算；
  24 种语言下拉点选（源语言含自动检测），按服务自动映射语言码；选中内容或整篇；长文本自动分块；后端代理无 CORS。
- **13 个 LLM 配置 / Any LLM**
  「当前配置」下拉直接内置**阿里云百炼（通义千问）、腾讯混元、百度千帆（文心）、火山方舟（豆包）、硅基流动**，
  加上 OpenAI、DeepSeek、Kimi、智谱与本地部署（Ollama、LM Studio、vLLM、llama.cpp），另支持 Anthropic 兼容；
  云服务漏填 Key 时给出明确指引；动作：格式美化、润色、重新撰写、**通用 Markdown 兼容重写**、摘要、自定义指令。
- **HTTP 代理 / Proxy**
  设置里可开关并自定义 IP / 端口，默认 `127.0.0.1:7890`（默认关闭）；`127.0.0.1` / `localhost` 等本机地址强制直连。
- **代码块折叠 / Code folding**
  渲染后每个代码块都有折叠按钮与「语言 · 行数」提示；状态按当前笔记记忆，切主题重渲染不丢。
- **快捷键 / Keyboard shortcuts**
  `F1` / `Ctrl+/` 打开完整清单（与「设置 → 关于」共用一份数据）；`Ctrl+,` 设置、`Alt+N` 新建、`Alt+I` 导入；
  编辑模式支持加粗、斜体、行内代码、链接、有序/无序列表、引用、`Ctrl+Enter` 保存回预览。浏览器保留键一律不抢。
- **配置持久化 / Persistent config**
  主题、数据目录、端口、访问令牌、翻译源、LLM 配置、导入规则全部保存到 `config.json`，启动自动载入；API Key 前端掩码。
- **可发布产物 / Release-ready**
  MIT 许可、中英文 README、GitHub/Gitee 双语发布指南、**186 项测试（含 19 项真实 Chromium E2E）**、示例笔记、离线资源下载脚本。

### Fixed · 修复（开发过程中由严格测试发现）

| # | 问题 / Issue | 修复 / Fix |
| --- | --- | --- |
| 1 | `/etc/passwd` 等 POSIX/UNC 绝对路径被当成相对路径 | `normalize_rel` 显式拒绝前导 `/`、盘符、`\\` |
| 2 | 移动目录后类别/标签元数据不跟随 | `shutil.move` 之前缓存 `was_dir` |
| 3 | 导入预览在「自动改名」策略下不显示最终 `-1.md` 路径 | 预览阶段即写回最终目标并保留 `original_dst` |
| 4 | 一次导入中多个同名文件可能撞到同一个 `-1.md` | 计划阶段维护 `reserved` 占用集合 |
| 5 | MyMemory 自动识别源语言时传 `auto|zh`，返回空译文 | 自动识别统一改用 `autodetect`（LibreTranslate 同样） |
| 6 | 严格离线模式下 CSS/JS 仍会悄悄回退 CDN | `source=local` 时不回退，并禁用 CSS 的 `onerror` 回退 |
| 7 | `+esm` 单文件存到本地后断网无法渲染 Mermaid（内部含 CDN 相对 import） | 离线资源改下载 UMD 单文件 `mermaid.min.js`，用 `<script>` 加载 |
| 8 | 预览模式替换选中文字时，若文字在源码中重复出现会替换错位置 | 检测到多处命中时明确提示改用源码编辑/复制，不静默改错 |
| 9 | 删除笔记后 TOC、编辑态、上次打开记录仍残留 | 删除时一并清空相关 UI 状态 |
| 10 | README/发布指南引用的 3 份文档因交付中断没落盘 | 补齐并新增 `test_docs.py`，任何断链都会让测试变红 |
| 11 | 翻译面板不能主动切换处理范围 | 与 AI 面板统一增加「处理范围」下拉 |
| 12 | **启动后冒出一个「标题」空框，ESC 与右上角 X 都关不掉；编辑器占位符与欢迎页还重叠显示** | 根因是 `.modal-backdrop{display:grid}`、`.welcome{display:grid}`、`.editor-wrap{display:flex}` 压过了 HTML 的 `hidden` 属性，且初始状态 X 未绑定事件。加全局 `[hidden]{display:none!important}`、给 X 加兜底绑定、ESC 改为按实际可见性判断，默认占位标题置空 |
| 13 | 上述交互问题缺少真实回归 | 新增 `tests/test_browser_ui.py`，用真实 Chromium 验证弹窗与编辑交互 |
| 14 | 翻译源缺少国内平台 | 新增百度翻译（MD5 签名）、有道智云（v3 SHA256 签名 + 长文本 `input` 规则）、彩云小译、DeepL、Azure；复合 Key 用 `A:B` 填在原有输入框，不改界面结构 |
| 15 | 无法设置代理 | 新增 `network.proxy`（默认 `127.0.0.1:7890`、默认关闭）；`_request` 统一走可配置 opener，本机地址强制直连，避免一开代理 Ollama 就失联 |
| 16 | 翻译源/目标语言要手输代码 | 新增 `LANGUAGES` 单一数据源与前端下拉（24 种 + 自动检测），后端按服务映射语言码（如 `zh-CN` → 百度 `zh` / 有道 `zh-CHS` / Azure `zh-Hans`），旧配置里的自定义码也不会静默丢失 |
| 17 | 在线 AI 缺国内平台 | 新增阿里云百炼、腾讯混元、百度千帆 V2、火山方舟、硅基流动 5 组官方 OpenAI 兼容预设 |
| 18 | LLM 配置下拉只有 Ollama | 默认 `profiles` 改为从 `LLM_PRESETS` 生成 13 个配置；新增 `need_key` 标记与「请在设置里选中它、填写 Key 并保存」的明确报错 |
| 19 | 渲染后的代码块不能折叠 | `enhancePreview` 末尾为每个 `<pre>` 套容器 + 折叠按钮/提示，状态存 `state.collapsedCode`，用 `#preview` 事件委托（不用会被净化的 `on*` 属性），打开新笔记时清空 |
| 20 | 快捷键太少且没有清单 | 新增 `SHORTCUTS` 单一数据源、F1 帮助弹窗、设置关于页共用表格；`Ctrl+,` / `Alt+N` / `Alt+I` 与编辑模式 9 组格式化快捷键；弹窗打开时自动让位，浏览器保留键不抢 |
| 21 | `config.example.json` 与 `DEFAULTS` 脱节 | 从 `DEFAULTS` 重新生成，并加 `test_docs.test_example_config_matches_defaults` 防止再次漏同步 |
| 22 | 浏览器 E2E 在高负载下偶发时序抖动 | 改用 `wait_for_selector` / `wait_for_function` 等真实 DOM 就绪，不再依赖固定 `wait_for_timeout` |

修复后重新执行完整套件：**186/186 OK**（含 **19 项**真实浏览器 E2E）。

### Security · 安全

- 后端统一路径规范化，拒绝目录穿越；服务默认只监听 `127.0.0.1`，可选访问令牌。
- 渲染结果经 DOMPurify 净化；默认清除 `<script>` 与事件属性，内嵌脚本需显式开启。
- 保存采用 SHA-256 乐观锁，避免两端同时编辑互相覆盖。
- `config.json`、`data/`、`web/vendor/` 均被 `.gitignore` 排除，避免 API Key 与私人笔记进仓库。

### Known limitations · 已知限制

- 默认渲染库走 CDN，首次使用需联网；离线方案：`python scripts/fetch_vendor.py` + 设置「仅本地 vendor」。
- 只迁移 `.md` 笔记文件；VNote 的 `vx_assets/<UUID>/` 图片不会跟随，需另行拷贝并修正链接。
- VNote 的 Flowchart.js（` ```flow ` + `st=>start:`）、PlantUML 等私有图表语法不会渲染，
  可用「✦ AI → 通用 Markdown 重写」转换。
- 真实 Chromium 已覆盖弹窗、代码块折叠、语言/LLM 下拉、设置项与快捷键交互；但离线环境拦截了 CDN，
  KaTeX/Mermaid 的**实际出图效果**与真实翻译/LLM 网络调用仍不做自动化断言，
  详见 [TEST_REPORT.md](TEST_REPORT.md) 的本机验收清单。

---

[1.0.0]: https://github.com/YOUR_GITHUB_ID/mdflow/releases/tag/v1.0.0
