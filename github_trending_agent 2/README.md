# GitHub Trending 项目榜 Agent

抓取 GitHub Trending 全语言日榜和周榜，保存历史快照、对比排名变化，并生成适合浏览和小红书分享的 HTML 榜单。

## 功能

- 获取 GitHub Trending daily / weekly 榜单（全语言）。
- 使用 SQLite 保存历史快照。
- 日榜与最近一次更早的 daily 快照比较；周榜与至少 7 天前最近一次 weekly 快照比较。
- 识别 NEW / UP / DOWN / STABLE / OUT。
- 展示 GitHub 仓库 Owner（开发者或组织）的真实头像；头像获取失败时使用项目名称首字母占位。展示项目名称、GitHub 原始英文 Description、总 Star、本周期新增 Star 和排名变化。
- **不调用任何翻译服务**。HTML、Markdown、JSON 均保留 GitHub 原始英文 Description。
- 生成日榜和周榜两套页面；每套榜单分为 Top 1–10、Top 11–20 两张独立 3:4 海报。
- Top 1–10 和 Top 11–20 全部使用统一的逐行列表布局，不对前三名进行特殊展示。每行包含排名及变化、Owner 头像/首字母、项目名称、原始英文 Description、本期新增 Star 和总 Star。
- **运行 Python 时不自动导出 PNG**。每张海报上方有「导出 PNG」按钮，点击后单独导出当前海报，尺寸为 1080×1440。
- 同时输出 HTML、Markdown、JSON。
- 保留「打印 / PDF」功能。

## 环境准备

建议 Python 3.10 或更高版本。

```bash
python -m venv .venv
# Windows PowerShell
.venv\\Scripts\\Activate.ps1

pip install -r requirements.txt
```

不再需要安装 Playwright 或 Chromium。

复制 `.env.example` 为 `.env`，按需修改配置。

### Clash 网络配置（头像下载）

头像由 Python 在生成榜单时提前下载到 `reports/assets/avatars_v2/`，并在生成 HTML 时转换为 Base64 直接嵌入 HTML。打开 HTML 显示头像时不再需要访问 GitHub 头像 CDN。若你使用 Clash 且 Python 请求没有自动经过 Clash，可在 Clash 客户端查看 **HTTP Port / Mixed Port**，在 `.env` 中填写：

```dotenv
GITHUB_PROXY=http://127.0.0.1:你的HTTP或Mixed端口
```

请使用 Clash 客户端实际显示的端口，不要照抄示例端口。若使用 TUN 模式且 Python 直连已被 TUN 正确接管，则保持 `GITHUB_PROXY=` 为空即可。程序不会关闭 TLS 证书验证。

如果通过代理访问头像域名时遇到 SSL hostname mismatch，程序还会对 `avatars.githubusercontent.com` 尝试配置的 GitHub CDN IP。该回退仅改变底层连接 IP，URL 主机名、TLS SNI 和 SSL 证书验证均保持不变；不会使用 `verify=False`。默认 IP 列表可通过 `GITHUB_AVATAR_IPS` 修改。

配置后先单独测试一个头像，不需要重新抓取 Trending：

```bash
python -m src.main --check-avatar octocat
```

测试成功会将头像保存到 `reports/assets/avatars_v2/`。测试失败时，终端输出会显示每一步的 HTTP 状态、最终 URL、代理模式和具体错误；也可以确认 `.env` 是否填写了正确的 Clash HTTP/Mixed 端口。

## 运行

在项目根目录执行：

```bash
python -m src.main
```

指定快照日期：

```bash
python -m src.main --date 2026-12-25
```

运行后会在 `reports/` 目录生成 HTML、Markdown 和 JSON。不会自动生成 PNG。

## HTML 自动格式化

程序生成 HTML 时会自动进行多行排版和缩进，不再把整个页面压缩成一两行。你可以直接在 VS Code 中搜索项目名称，定位到对应的 `<p>` Description，然后把英文替换成自己的中文。

为了避免 HTML 中出现很长的 CSS / JavaScript 代码，页面样式和交互脚本仍作为独立文件放在 `reports/assets/` 中。头像图片则直接 Base64 嵌入 HTML。请将 HTML 与同级 `assets` 文件夹一起保留或复制；头像图片目录不需要随 HTML 分发。

## 如何把英文 Description 手动改成中文

1. 运行程序后，打开 `reports/YYYY-MM-DD_github_trending.html`。
2. 使用 VS Code、Notepad++ 或其他代码编辑器打开。
3. 搜索项目名称，找到该项目对应的 `<p>英文 Description</p>`。
4. 直接把英文替换成你自己翻译的中文，保存 HTML。
5. 用浏览器重新打开或刷新 HTML，检查排版。
6. 确认无误后，点击对应海报上方的「导出 PNG」按钮。

**注意：** HTML 是本次运行生成的报告文件。再次运行程序并生成同名日期报告时，会覆盖该 HTML。建议手动翻译完成后另存一份，或在再次运行前备份已经编辑的 HTML。手动修改 HTML 不会改变 JSON、Markdown 或数据库中的原始英文。

## 如何导出 PNG

- 在浏览器中打开生成的 HTML。
- 切换到日榜或周榜。
- 找到要导出的海报（Top 1–10 或 Top 11–20）。
- 点击海报上方的「导出 PNG」。
- 浏览器会下载对应的 1080×1440 PNG。

导出按钮使用 html2canvas。首次打开页面时需要能够访问 CDN 加载该脚本；如果按钮提示导出组件加载失败，请检查网络并刷新页面。GitHub 用户/组织头像优先从 `https://github.com/{owner}.png` 获取；失败时查询 GitHub API 的 `avatar_url`，再尝试解析公开个人主页。请求支持 `.env` 中的 `GITHUB_PROXY`，并对网络错误及 429/5xx 响应进行有限重试。若头像 CDN 经代理时发生 TLS 主机名不匹配，则自动尝试已配置的 CDN IPv4，仍然验证原始域名的证书。图片会校验 MIME 类型和真实图片格式。仍然获取不到头像时，才显示项目名称首字母。头像原始文件保存在 `reports/assets/avatars_v2/` 作为缓存；生成 HTML 时图片会 Base64 内嵌，因此头像本身不依赖该图片目录。页面的 CSS 和 JavaScript 仍位于 `reports/assets/`，所以请继续将 HTML 与同级 `assets` 文件夹一起保留。

## 后期修改 HTML 样式

- `templates/ranking.css`：海报颜色、字体、字号、间距、布局等 CSS 样式。
- `templates/ranking.js`：日榜/周榜切换、PNG 导出和打印功能。
- `src/report.py`：HTML 元素的生成逻辑，例如项目字段、标题和每个项目的 HTML 结构。

修改 CSS 或 JS 模板后，重新运行程序会把最新样式/脚本写入新生成的 HTML。若只是翻译某个项目的 Description，直接编辑 `reports/` 中生成的 HTML 即可，不需要修改 Python 代码。

## 报告输出

每次运行后：

- `reports/YYYY-MM-DD_github_trending.html`：可编辑的完整 HTML 页面，包含四张海报。
- `reports/YYYY-MM-DD_github_trending.md`：Markdown 榜单。
- `reports/YYYY-MM-DD_github_trending.json`：结构化数据，Description 保留英文原文。
- `reports/assets/avatars_v2/`：GitHub 用户/组织头像缓存；头像不可用的项目使用首字母占位。
- `reports/assets/ranking.css`：本次报告使用的样式文件副本。
- `reports/assets/ranking.js`：本次报告使用的交互脚本副本。

## 项目结构

```text
github_trending_agent/
├── src/
│   ├── config.py
│   ├── models.py
│   ├── fetcher.py
│   ├── storage.py
│   ├── compare.py
│   ├── report.py
│   └── main.py
├── templates/
│   ├── ranking.css
│   └── ranking.js
├── data/
├── reports/
├── requirements.txt
├── .env.example
└── README.md
```

## 注意事项

1. GitHub 没有官方 Trending REST API。本项目解析 GitHub Trending HTML，上游页面结构变化时可能需要更新 `src/fetcher.py`。
2. 若 GitHub 对自动化请求进行限制，可能需要降低抓取频率。
3. 首次运行只建立历史基线；连续运行后才会出现有意义的日榜、周榜变化。
4. `OUT` 仅表示项目不在当前榜单中，不代表项目停止维护。
5. Trending 页面并非稳定结构化数据源；Star 数据以页面可解析内容为准，未解析到时显示为 `—`，不代表为 0。

## 本次修复补充

- 海报每页按榜单排序后的数组位置切分：第一页取前 10 个，第二页取第 11–20 个，确保 Top 11 从第二页第一行开始。
- 每张海报的项目列表固定为 10 个等高网格行，避免最后一行受到 flex 剩余空间、页脚或截图裁切影响。
- PNG 导出前等待字体与头像图片加载，并在截图克隆文档中固定海报和列表尺寸，导出尺寸校验为 1080×1440。
- Owner 头像依次尝试 GitHub 头像直链、GitHub 用户 API、GitHub 公开个人主页的 Open Graph / Twitter / avatar 图片地址；遇到头像 CDN TLS hostname mismatch 时，会尝试已配置的 CDN IP 并保留证书验证；均失败才使用项目首字母。
- 头像在生成时转换为 Base64 嵌入 HTML，浏览器打开报告时无需重新访问 `avatars.githubusercontent.com`。网络策略或 GitHub 限流仍可能导致部分头像无法下载。


## 头像与 PNG 导出调试（新增）

- 运行后查看 `reports/avatar_debug.json`，其中逐个记录 Owner 的头像来源、HTTP 状态码、Content-Type、最终 URL、文件大小、缓存命中和失败原因。
- 终端会输出头像成功数、失败数；如果失败，会打印每个 Owner 的请求阶段及错误。
- HTML 页面底部新增「头像 / PNG 导出调试信息」面板，显示浏览器实际加载成功/失败的头像、每张海报的尺寸、每一行的坐标和最后一次 PNG 导出诊断。
- 浏览器控制台也会输出 `[avatar-debug]` 和 `[png-debug]` 日志。
- 可选配置 `.env` 中的 `GITHUB_PROXY`，让 Python 头像下载明确经过 Clash HTTP/Mixed 代理端口；也可配置 `AVATAR_TIMEOUT`、`AVATAR_RETRIES` 和 `AVATAR_WORKERS`。
- 可选配置 `.env` 中的 `GITHUB_TOKEN`，使用 GitHub Personal Access Token 提高 API 速率限制。只需要公开仓库读取权限，不要把 Token 分享给他人。
- PNG 导出列表改为 10 行固定 111px 高度，海报其他区域按固定尺寸分配，减少小数像素造成的 html2canvas 渲染伪影。导出诊断会记录截图前的真实元素尺寸和图片加载状态。
