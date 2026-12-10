<div align="center">

# MdFlow

**Your notes stay files. Your folders stay the tree.**

A local Markdown notebook built with Python + plain HTML/CSS/JS.
Its data directory is directly interchangeable with **VNote** and **LearnData**.

[![Python](https://img.shields.io/badge/Python-3.9%2B-blue)](https://www.python.org/)
[![License](https://img.shields.io/badge/License-MIT-green)](LICENSE)
![Deps](https://img.shields.io/badge/dependencies-0-orange)
[English](README.en.md) · [中文](README.md) 

</div>

---

## Why

VNote's `data/`, LearnData's `src/` and MdFlow's `data/` are all just a tree of `.md` files.
MdFlow adds no database and no proprietary format: categories, tags and stars live in
`.mdflow/meta.json` (a dot-directory with no `.md` inside, ignored by VuePress and VNote).
Migrating between the three is literally "copy the `.md` tree".

On top of that it fixes the usual gaps of plain-text notes on the web: math, diagrams,
syntax highlighting, embedded forms, translation and AI rewriting — with a
**preview-first** reading experience.

## Features

| | Capability | Details |
| --- | --- | --- |
| 1 | Preview first | Notes open rendered; click **Edit**, **Chart**, double-click, or `Ctrl+E` for Markdown source; `Ctrl+S` saves |
| 2 | Clean UI, many themes | Three-pane layout, tree, TOC, **14 light/dark themes** (Xuanzhi, GitHub, Nord, Gruvbox, Catppuccin…), persisted |
| 3 | Broad rendering | KaTeX (`$…$`, `$$…$$`, `\(…\)`, `\[…\]`), Mermaid flowcharts/sequence diagrams, embedded HTML forms, highlight.js Common + 40 extra languages, JSON/YAML/XML/TOML highlighting, **collapsible code blocks** |
| 4 | Smart import | Single file or recursive directory, original tree preserved; target path, category, conflict policy, ignore rules; auto-detects VNote / LearnData / MdFlow and skips `vx_*`, `.vuepress`, etc. |
| 5 | Translation | **10 providers**: keyless MyMemory / Google gtx / LibreTranslate / Lingva, Chinese services **Baidu / Youdao / Caiyun**, DeepL, Microsoft Azure, custom HTTP; clickable **language dropdowns** (24 languages); selected text or whole note; automatic chunking; backend-proxied (no CORS) |
| 6 | Any LLM | **13 built-in profiles** selectable directly: **Alibaba Bailian/Qwen, Tencent Hunyuan, Baidu Qianfan, Volcengine Ark/Doubao, SiliconFlow**, plus OpenAI, DeepSeek, Kimi, GLM and local Ollama / LM Studio / vLLM / llama.cpp; Anthropic-compatible too. Actions: beautify, polish, rewrite, **portable Markdown rewrite**, summarize, custom |
| 7 | Persistent config | Themes, vault path, port, **proxy**, providers, LLM profiles and import rules saved to `config.json`, loaded at startup; API keys masked in the UI |
| 8 | HTTP proxy | Toggle and set IP / port in Settings → General; defaults to `127.0.0.1:7890`; localhost runtimes (Ollama…) always bypass it |
| 9 | Code folding | Every rendered code block has a fold / expand button; state survives theme re-render |
| 10 | Shortcuts | `F1` / `Ctrl+/` opens the full list; editing shortcuts for bold, italic, inline code, links, lists, quotes and `Ctrl+Enter` save-and-preview |
| 11 | Release-ready | 186 tests (19 browser E2E), MIT license, bilingual docs, GitHub/Gitee publishing guide: [PUBLISH.en.md](PUBLISH.en.md) |

## Quick start

Requires **Python 3.9+**, zero third-party packages. Renderer libraries load from CDN by default
(first run needs internet); see [Offline](#offline) for a fully local setup.

```bash
cd mdflow
python -m mdflow                       # or double-click scripts/start.bat on Windows
# opens http://127.0.0.1:8765/

python -m mdflow --vault "F:/package/VNote-4.16.1-win64/data"
python -m mdflow --vault "F:/project/LearnData/src" --port 9000

pip install -e . && mdflow --no-browser   # optional CLI install
```

Click **Load example notes** in the sidebar to see math, diagrams, highlighting and forms.

### Shortcuts

| Key | Action |
| --- | --- |
| `Ctrl/⌘+S` | Save (edit mode) |
| `Ctrl/⌘+E` | Toggle preview / source |
| `Ctrl/⌘+P` | Back to preview |
| `Ctrl/⌘+K` | Focus search |
| `Tab` | Insert two spaces in the editor |
| `Esc` | Close dialog |

## Directory compatibility

```
MdFlow data/              VNote data/             LearnData src/
├── downloads/            ├── downloads/          ├── downloads/
│   ├── a.md              │   ├── a.md            │   ├── a.md
│   └── crawler/b.md      │   └── crawler/b.md    │   └── crawler/b.md
├── links/tools.md        ├── links/tools.md      ├── links/tools.md
├── vx_assets/ (skip)     ├── vx_assets/ (auto)   ├── .vuepress/ (config)
└── .mdflow/meta.json     └── vx_notebook/        └── node_modules/
```

- Only note files are copied (`.md` by default, configurable). Nothing else is touched.
- Directory levels, file names (Chinese, spaces, multiple dots) and case are preserved.
- `.mdflow/meta.json` contains no `.md`, so VuePress and VNote ignore it.
- Nothing is deleted unless the migration script is explicitly called with `--delete-extra`.

### Import wizard (UI)

**＋ Import** → local path (a `.md` file or a whole directory) or browser file/folder picker
(`webkitdirectory` keeps relative paths) → set target sub-path, category
(blank = inferred from the top-level folder), conflict policy (skip / overwrite / rename)
and ignored directories → **① Preview** shows every `source → destination` line plus a
detection hint → **② Confirm**.

### Migration script (CLI)

```bash
python scripts/migrate.py --src "F:/package/VNote-4.16.1-win64/data" \
                          --dst "F:/project/LearnData/src" --dry-run
python scripts/migrate.py --src "F:/project/LearnData/src" --dst "./data"
python scripts/migrate.py --src "./data" --dst "F:/package/VNote-4.16.1-win64/data" \
                          --mode overwrite
python scripts/migrate.py --src ... --dst ... --path-map map.json --strip-space
```

`map.json` maps single path segments, e.g. `{"下载工具": "download"}`. Leave it empty to
keep Chinese names — VuePress/VitePress handle them fine.

> Note: VNote images live under `vx_assets/<UUID>/` and are intentionally not copied.
> Re-link or copy them separately if you need images on the web.

## Rendering

- **Math**: KaTeX auto-render; delimiter mode configurable (all / dollars / brackets).
  Escape literal dollar amounts as `\$100`.
- **Diagrams**: ` ```mermaid ` fences. VNote's Flowchart.js (` ```flow ` with `st=>start:`) and
  PlantUML are not rendered — use **AI → Portable Markdown rewrite** to convert them.
- **HTML forms**: `form/input/select/textarea/button/fieldset/details` allowed by default;
  `<script>` and `on*` attributes are stripped. Form submission is intercepted with a hint.
- **Highlighting**: highlight.js Common bundle plus 40 on-demand languages
  (Kotlin, Swift, Scala, Dart, Lua, PowerShell, Zig, Julia, LaTeX, Dockerfile, Nginx, GraphQL…).
- **Safety**: DOMPurify sanitization, backend path-traversal rejection, binds to `127.0.0.1`
  by default, optional access token.

### Offline

```bash
python scripts/fetch_vendor.py
python scripts/fetch_vendor.py --mirror https://unpkg.com
```

Then choose **local vendor only** in Settings → Rendering. `web/vendor/` is gitignored.

## Translation & LLM

Select text (or nothing = whole note) → **文/A Translate** or **✦ AI** → confirm
copy / replace selection / replace whole note / save as a new note.

**10 translation providers**: keyless MyMemory (default), Google gtx, LibreTranslate and Lingva;
Chinese services **Baidu Translate, Youdao Zhiyun, Caiyun Xiaoyi**; DeepL and Microsoft Azure;
plus custom HTTP. Source and target languages are picked from **dropdowns** (24 languages,
plus auto-detect for the source); internal codes are mapped per provider automatically.
Composite credentials go into the single "API Key" field as `APPID:secret` and signatures
(MD5 for Baidu, SHA256 v3 for Youdao) are computed locally. Long text is chunked and rejoined;
all requests are issued by the local backend.

An optional **HTTP proxy** (Settings → General, default `127.0.0.1:7890`, off by default)
applies to cloud translation and cloud LLMs only — localhost runtimes always connect directly.

For LLMs, pick one of **13 built-in profiles** from the dropdown, fill its API key and save,
or use "one-click preset" for any OpenAI-compatible endpoint. Domestic platforms included:
**Alibaba Bailian / Qwen, Tencent Hunyuan, Baidu Qianfan / Ernie, Volcengine Ark / Doubao,
SiliconFlow**. Others: OpenAI, DeepSeek, Moonshot, Zhipu and local Ollama / LM Studio /
vLLM / llama.cpp (all speak `/chat/completions`, no key needed). Click **Test connection**
to verify. Keys stay in local `config.json` and are returned masked (`********`).

The **Portable Markdown rewrite** action normalizes formulas to `$…$`, diagrams to
` ```mermaid ` + `flowchart TB`, removes platform-specific syntax/HTML, and labels every code
fence — targeting GitHub, GitLab, Gitee, VuePress, VitePress, Obsidian, Typora, Yuque and
WeChat editors.

## Keyboard shortcuts

Press **F1** or `Ctrl+/` for the full list (also in Settings → About). Other shortcuts stand aside while a modal is open.

| Global | |
| --- | --- |
| `Ctrl+S` / `Ctrl+E` / `Ctrl+P` | Save / toggle preview-edit / back to preview |
| `Ctrl+K` / `Ctrl+,` | Focus global search / open Settings |
| `Alt+N` / `Alt+I` | New note / Import |
| `F1` / `Ctrl+/` / `Esc` | Shortcut help / close modal |

| Markdown editor | |
| --- | --- |
| `Ctrl+B` / `Ctrl+I` / ``Ctrl+` `` | Bold / italic / inline code around the selection |
| `Ctrl+Shift+K` | Insert link `[text](https://example.com)` with the caret on the URL |
| `Ctrl+Shift+7` / `8` / `9` | Ordered list / bullet list / quote (press again to remove) |
| `Ctrl+Enter` | Save and return to preview |
| `Tab` | Insert two-space indent |

Browser-reserved combinations (`Ctrl+T`, `Ctrl+N`, `Ctrl+L`, `Ctrl+W`, F5 …) are never intercepted.
Editing shortcuts only fire when the caret is inside the Markdown editor.

## Configuration

`config.json` is generated on first run, loaded at startup and gitignored:

```jsonc
{
  "vault": "",                      // empty = ./data ; may point at VNote data / LearnData src
  "server": { "host": "127.0.0.1", "port": 8765, "token": "" },
  "ui":     { "theme": "xuanzhi", "default_mode": "preview" },
  "render": { "source": "auto", "math_delimiters": "all", "allow_html_forms": true },
  "translate": { "default_provider": "mymemory", "target_lang": "zh-CN" },
  "llm":    { "active_profile": "ollama", "profiles": { } },
  "import": { "conflict": "skip", "keep_top_dir": true, "path_map": {} }
}
```

See `config.example.json` for the full template. Host/port changes require a restart.

## Project layout

```
mdflow/
├── mdflow/{app,vault,config,providers,server}.py   # backend, stdlib only
├── mdflow/web/{index.html,app.js,style.css,themes.css}
├── scripts/{migrate.py,fetch_vendor.py,start.bat,start.sh}
├── examples/示例笔记/        # math, diagrams, 10+ languages, HTML forms
├── tests/                    # 186 unit / integration / browser E2E / static checks
├── PUBLISH.md / PUBLISH.en.md
└── TEST_REPORT.md
```

## Tests

```bash
PYTHONPATH=. python -m unittest discover -s tests -v
```

**186 tests pass** (including 19 real-Chromium E2E checks; see [TEST_REPORT.md](TEST_REPORT.md)): config persistence & secret masking,
traversal protection, CRUD with optimistic locking, tree sorting, VNote/LearnData import
compatibility, conflict policies, upload import, search, zip backup, every REST endpoint
against a real local HTTP server, auth, translation & LLM adapters (network mocked),
migration CLI, end-to-end VNote→MdFlow→LearnData round trip, frontend JS/DOM static checks, and real-browser modal visibility, code folding, language dropdowns, settings and keyboard shortcuts.

Not covered: visual KaTeX/Mermaid rendering inside a real browser (no browser or external
network in the build sandbox). A local acceptance checklist is at the end of TEST_REPORT.md.

## License & contributing

MIT — see [LICENSE](LICENSE). Issues and PRs welcome, see [CONTRIBUTING.md](CONTRIBUTING.md).
Full GitHub/Gitee release commands: [PUBLISH.en.md](PUBLISH.en.md).
