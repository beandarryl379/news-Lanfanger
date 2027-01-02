# 每日全球财经情报（项目：A股财经情报看板）

一个公开只读、移动端优先的财经行业情报看板：每天北京时间 **08:00 / 12:00 / 18:00 / 21:00** 自动采集、去重、过滤个股琐事、结构化解读并生成静态看板；**每天 21:00** 可把“每日总结”推送到企业微信群机器人。电脑和手机用同一个链接浏览，可直接分享。

> 本项目只做公开资讯聚合与辅助解读，不提供买卖点、目标价或收益承诺，**不构成投资建议**。没有明确对应个股时显示“未明确对应个股”，不编造股票代码，不强行荐股。

![桌面端预览](docs/preview-desktop.png)
![移动端预览](docs/preview-mobile.png)

## 当前上线状态（如实说明）

- **公开看板（可直接分享给电脑/手机）**：https://beandarryl379.github.io/news-Lanfanger/
- **GitHub 仓库**：https://github.com/beandarryl379/news-Lanfanger
- **当前公网数据**：2027-01-02 20:00（北京时间）；真实 DeepSeek 已接通，最近一次已部署数据含 22 条 AI 解读与 144 条规则摘要（共 166 条；AI 每轮有处理上限，缓存与额度优先给重要条目，其余降级规则摘要）。
- **AI 状态**：DeepSeek Key 已配置在 GitHub Secrets；批处理、严格 JSON 校验、缓存、额度优先给高重要度条目、校验失败自动降级规则摘要。当前默认模型为 `deepseek-flash`，可用 Variable `DEEPSEEK_MODEL` 覆盖。
- **企业微信状态**：`WECOM_WEBHOOK_URL` 尚未配置，因此真实微信推送尚未验收。看板更新不受影响；页面页脚的“推送预览”无需 Webhook 即可查看每日总结 Markdown。
- **定时状态**：GitHub Actions 主 cron 已改为每天 4 个时段；GitHub 的 `schedule` 平台可能延迟数分钟到数小时，工作流另有每小时 `:25` 的漏更补偿检查（已是最新则跳过，只有确实漏更才补跑，避免重复 AI 费用与重复推送）。推送 `app/`、`web/`、`config/`、`tests/`、`requirements.txt` 或工作流文件到 `main` 会自动触发一次更新与部署；工作流自己提交的 `data/`、`site/` 变更不会触发，避免循环。
- **第二阶段（移动端 App 风格改造）**：已提交并部署到公网，Actions #5（`push` 触发，commit `7fd84d9`）成功，公网页面已实测为新版“今日重要 / 国内新闻 / 国际新闻 / 利好表格”、近 15 日日历、导出与推送预览；本地验证为 `pytest -q` 52 项通过、浏览器 48 项界面检查 + 29 项导出/预览检查通过。

**已知边界**：
- GitHub Actions 的定时触发不保证整点，重要时刻可手动触发；严格整点需要外部定时器，不在本免费方案内。
- 企业微信群机器人只能发到企业微信**内部群**。外部群（有个人微信成员）不能添加群机器人；推送到个人微信没有稳定官方方案，限制与替代方案见下文。
- `config/events.yaml` 已内置 10 条经核实的 2027 年日程（7 次 FOMC 利率决议、全国人大开幕、统计公报与 2 月 PMI）；其他日期由你核实后自行添加，不编造事件日期。
- 个股琐事过滤和 P0–P3/P0–P5 判断由规则 + AI 完成，边界案例可能误判；可在配置中调整或暂时停用过滤。

## 第二阶段改了什么

| 需求 | 已实现 |
|---|---|
| 紧凑头部，移动端首屏更像新闻 App | 深色紧凑头部，只保留标题与“更新时间：YYYY-MM-DD HH:mm（北京时间）”和分享按钮；无大图 banner |
| 近 15 日日历回看 + 重大事件提醒 | 桌面/手机横向日期条，可点任意一天；`events.yaml` 中任意支持等级的事件都会显示圆点和名称/时间/影响说明，其中 `extreme` 日期额外高亮；无数据日期显示“当日暂无汇总” |
| 取消早晚报，重做频道 | 今日重要 / 国内新闻 / 国际新闻 / 利好表格 + 板块多选、方向/行业/个股/重要度筛选、搜索；早晚报窗口和推送已从产品与界面移除 |
| 四个时段更新 | cron `0 0,4,10,13 * * *`（UTC）= 北京时间 08:00 / 12:00 / 18:00 / 21:00；每小时 `:25` 补偿检查 |
| 每日总结推送与预览 | 自动任务仅在 21:00 档发送一次“每日总结”；08:00/12:00/18:00 只更新看板不推送；手动可用 `push=true` 补发；页面 footer“推送预览”和 workflow `preview=true` 可无副作用预览 |
| 当日利好可视化表格 | 字段：事件/驱动、核心事实、利好板块、影响等级（P0–P5）、影响强度、关联度、相关个股、方向、来源、发布时间；按板块/影响等级/相关性/重要程度筛选并排序；移动端内部横向滚动 |
| 优先级与影响梯度 | 重要度 P0 极其重要 / P1 很重要 / P2 重要 / P3 一般；板块影响与个股影响分别用 极强/强/中/弱；关联度 极高/高/中/低；颜色和标签区分 |
| 过滤纯个股琐事 | `config/filter_rules.json`：先匹配 `trivial_patterns`，再匹配行业级 `keep_patterns` 保留；减持、增持、质押、回购、定增、重组、问询、诉讼、人事变动等不进入信息流，行业级重大例外保留；日志记录被过滤原因 |
| 核心事实有信息增量 | 提示词要求 50–80 字（硬性校验 40–140 字），禁止复述标题；必须写清发生了什么、关键结论/动作、为什么重要或影响谁；信息不足须写“原文未披露具体措施/影响待确认”；AI 解读放在展开详情里 |
| 结构化解读字段 | `core_fact`、`importance_level`(P0–P3)、`impact_level`(P0–P5)、`direction`、`industries`、`sectors`、`stocks`（名称/代码/理由/置信度，可为空）、`logic`、`sector_impact`、`stock_impact`、`relevance`、`driver_event`、`confidence`、`risks`、`disclaimer`；股票代码必须经本地 5586 只 A 股表 + 名称消歧双重校验 |
| 筛选结果导出 | 表格可按当前筛选结果导出 Excel 可打开的 CSV（UTF-8 BOM）或 JSON；移动端可用；导出包含来源链接、个股理由与免责声明 |
| 容错 | 抓取失败保留已有数据并显示来源状态；AI 失败/校验失败降级规则摘要并标记，不反复计费；公开站点错误信息脱敏；日志不包含密钥 |

## 改了哪些文件（第二阶段）

| 范围 | 文件 | 说明 |
|---|---|---|
| 配置 | `config/events.yaml`（新）、`config/filter_rules.json`（新）、`config/sectors.json`（新） | 事件日历、过滤规则、细颗粒度板块字典 |
| 配置 | `config/settings.json`、`config/prompt.txt`、`config/keywords.json` | 新显示/排序/AI/推送参数；50–80 字核心事实与 P0–P5 提示词；过滤与事件关键词 |
| 后端 | `app/filters.py`（新）、`app/config.py`、`app/fallback.py`、`app/ai.py` | 个股琐事过滤、配置加载、新字段规则降级、AI 严格校验 |
| 后端 | `app/storage.py`、`app/pipeline.py`、`app/digest.py` | 新字段迁移与保存；流水线接入过滤与新分析；按四时段生成 `slot`/`daily`/`latest` 摘要，21:00 自动总结 |
| 后端 | `app/generator.py`、`app/schedule.py`、`app/wecom.py`、`app/cli.py` | 新公开 JSON、四时段补偿、每日总结 Markdown、`preview-push` 预览命令 |
| 前端 | `web/index.html`、`web/styles.css`、`web/app.js`（构建同步到 `site/`） | 移动端优先整体重构；日历/事件、频道、筛选、卡片、详情抽屉、可视化表格、导出、推送预览 |
| 自动化 | `.github/workflows/update-dashboard.yml` | 四时段 cron、小时补偿、`preview` 输入、21:00 每日总结推送逻辑 |
| 测试 | `tests/test_*.py` | 52 项测试覆盖新字段、过滤、四时段、每日总结、预览、导出数据、事件日历等级、防编造与降级 |
| 数据/文档 | `data/news.db`、`site/`、`docs/preview-*.png`、`README.md`、`release/` | 本地重建后的数据库和静态站点；预览图与说明更新 |

旧版数据库升级时 `storage.py` 会自动补齐新增列（迁移不删旧数据）；AI 已缓存条目继续复用，未处理条目按新的重要度优先顺序继续处理，不需要删除数据库。

## 目录结构

```text
app/                  Python 后端：采集、去重、过滤、规则/AI 解读、SQLite、静态生成、本地 API、企业微信
config/               信源、关键词、行业/板块、事件、过滤规则、提示词、运行参数、A 股代码表
web/                  看板源码：index.html / styles.css / app.js / favicon.svg
site/                 构建产物（GitHub Pages 实际部署目录）
data/news.db          SQLite（保留最近 30 天；日志不入库）
tests/                pytest 测试
scripts/              更新股票代码表等辅助脚本
.github/workflows/    GitHub Actions 定时/手动触发、Pages 部署、可选 Cloudflare 镜像
docs/                 实施计划与预览截图
```

## 本地验证（可选；不想装环境可直接看公网链接）

需要 Python 3.11+（推荐 3.12）。在项目根目录 PowerShell：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:PYTHONIOENCODING='utf-8'

# 跑自动化测试（当前应为 50 passed）
.\.venv\Scripts\python.exe -m pytest -q

# 不抓取、不调 AI，用现有数据库重新生成看板和摘要（最快）
.\.venv\Scripts\python.exe -m app.cli generate --mode auto

# 启动本地预览
.\.venv\Scripts\python.exe -m app.cli serve --host 127.0.0.1 --port 8765
```

打开 `http://127.0.0.1:8765/`。手动逐项检查：

1. 头部只有标题与更新时间；手机 390px 宽无横向页面溢出。
2. 点“近 15 日”任意一天：有数据换当天汇总，无数据显示“当日暂无汇总”；若 `events.yaml` 有事件，日期上有金点，点击后出现事件说明。
3. 频道含“今日重要 / 国内新闻 / 国际新闻 / 利好表格”；筛选“半导体”“深科达”等应即时生效。
4. “利好表格”可切重要程度到“全部级别”，可按板块/影响等级/相关性/排序筛选，并能导出 CSV/JSON。
5. 点任一卡片打开详情，展开后有核心事实、方向、利好行业/板块、相关个股（或“未明确对应个股”）、传导逻辑、风险、来源与免责声明。
6. 页脚点“数据来源与运行状态”看 22 个信源状态；点“推送预览”看每日总结 Markdown 分页预览。
7. 页脚“看板说明”可查看说明；任何页面都应显示“不构成投资建议”。

本地手动模拟运行（不会改变四时段规则，只是用当前北京时间决定生成摘要）：

```powershell
# 完整采集 + AI + 生成看板；不推送（安全测试）
.\.venv\Scripts\python.exe -m app.cli run --mode auto --no-ai --push never

# 接入本地 .env 的 DeepSeek（可选）并生成
.\.venv\Scripts\python.exe -m app.cli run --mode auto --push never

# 只生成每日总结 Markdown 预览，不发送、不需要 Webhook
.\.venv\Scripts\python.exe -m app.cli preview-push --mode daily --output push-preview.md
```

本地 `.env` 可参考 `.env.example`：`DEEPSEEK_API_KEY`、`DEEPSEEK_BASE_URL`、`DEEPSEEK_MODEL`、`WECOM_WEBHOOK_URL`、`DASHBOARD_URL`；`.env` 已被 `.gitignore` 忽略。没有 Key 时所有条目使用规则摘要，仍可完整运行；需要时到 `https://platform.deepseek.com/api_keys` 创建 Key（按量计费，是否赠送/余额与单价以官方页面为准），不要发到聊天或截图中。

## 部署、定时与手动触发

仓库已开启 GitHub Pages（Source = GitHub Actions）。公开链接：`https://beandarryl379.github.io/news-Lanfanger/`。如果你迁移仓库或绑定自定义域名，链接按 GitHub Pages 规则变化；被改名后旧链接会 404。

### 四个时段自动更新

- 工作流：`.github/workflows/update-dashboard.yml`
- 主 cron：`0 0,4,10,13 * * *`（UTC）= 北京时间 08:00、12:00、18:00、21:00。
- 补偿 cron：`25 * * * *`，每小时第 25 分检查 `site/data.json` 的 `generated_at` 是否已覆盖最近应出的时段；已覆盖则跳过，未覆盖才补跑。手动触发和代码/配置 push 触发始终执行（push 触发不自动推送企业微信）。
- 21:00 档若带 Webhook，会自动生成并发送一次“每日总结”；其他三档只更新看板；错过 21:00 但在下一交易日 08:00 前补跑成功，仍会补发；08:00 之后的新档只更新看板，需要补发时用手动 `push=true`。
- GitHub Actions 的 `schedule` 可能延迟、丢触发或仓库 60 天无活动后被暂停；这是平台限制。看到延迟先打开 Actions 最近一次运行状态；若定时未准点，在 Actions 页面点 **Enable workflow**，或直接手动运行。

### 手动触发一次（含“四时段”说明）

页面上的 cron 只能按真实时钟运行；手动触发无法“指定 08:00/12:00”——选 `auto` 时总是用当前北京时间的最近时段，选 `full` 时做 30 天全量。要立刻验证新版或补发，按以下步骤：

1. 打开仓库 **Actions** → 左侧 **Update finance dashboard** → **Run workflow**。
2. 下拉选项：
   - `Branch`：`main`
   - `mode`：`auto`（按当前北京时间生成摘要）或 `full`（30 天全量）
   - `push`：默认 `false`（不推送，安全）
   - `preview`：默认 `false`；设 `true` 只生成企业微信每日总结预览，不发消息、不抓取、不改数据
3. 点绿色 **Run workflow**，等 `Collect, analyze, build and commit` 和 `Deploy to GitHub Pages` 都变绿（首次/全量可能 3–10 分钟；AI 处理更慢）。
4. 成功后可打开公开链接并在手机上检查；Actions 运行页的 **Summary** 会显示本次数据与推送情况。

常用组合：

| 目的 | mode | push | preview |
|---|---|---|---|
| 只测试代码/生成看板，不推送 | auto 或 full | false | false |
| 测试真实企业微信推送（需已配 Webhook） | auto | **true** | false |
| 只看推送内容、不发送 | 任意 | false | **true** |

- 定时运行自动发送每日总结，不需要人工点击；但 GitHub 队列可能延迟。若要定时更准时，只能外接可靠定时器、由它调用 GitHub API 触发 `workflow_dispatch`，不在本免费方案内，本项目不代收任何账号凭据。
- `preview=true` 时会跳过入库/部署，只在 Actions Summary 和 Artifact `wecom-preview` 输出 Markdown；也可直接在页面页脚点“推送预览”。

### 企业微信群机器人 Webhook

1. 打开企业微信客户端 → 进入一个**企业内部群**（外部群/有个人微信成员的群不能添加群机器人）。
2. 群聊右上角 **…** → **群机器人** → **添加机器人** → **新创建一个机器人**，填名字（如“财经情报助手”）。
3. 复制生成的 Webhook（形如 `https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=...`）。
4. 回到 GitHub 仓库 → **Settings → Secrets and variables → Actions → Secrets → New repository secret**，Name 填 `WECOM_WEBHOOK_URL`，Value 粘贴完整地址，保存；不要发到聊天或截图里。Key 已配好，无需重复添加。
5. 用上表“测试真实企业微信推送”组合手动运行；成功条件：Actions 绿色，群内收到标题、Top 条目、核心事实、方向/影响、板块、看板链接和免责声明；超长自动分页（最多 2 页），失败写入日志且不阻塞看板更新。页面页脚会显示推送状态。
6. 更换 Webhook：在同一 Secrets 位置点 `WECOM_WEBHOOK_URL → Update`；旧机器人建议删除。怀疑泄漏时删除机器人并重建。

**推送到个人微信**：企业微信群机器人不能私聊或推到个人微信；外部群不支持机器人。可行的官方替代是用企业微信**自建应用** + 接收人关注“微信插件”，需要企业管理员提供 `CorpID`、`AgentId`、应用 `Secret` 并配置可信 IP/可见范围，且受微信插件策略与额度限制；本项目未实现该适配器。`itchat`/`Wechaty` 等非官方个人微信机器人有封号、掉线和协议失效风险，不采用。

### Cloudflare Pages（可选镜像，未开启）

`.github/workflows/update-dashboard.yml` 内置 `cloudflare` 作业，默认关闭。若国内访问 GitHub Pages 不稳定：注册/登录 Cloudflare → **Workers & Pages → Create → Pages** 创建 Direct Upload 项目；在 **My Profile → API Tokens** 创建带 **Account → Cloudflare Pages → Edit** 的 Custom Token；复制 Account ID；在 GitHub 仓库 Secrets 增加 `CLOUDFLARE_API_TOKEN`、`CLOUDFLARE_ACCOUNT_ID`，Variables 增加 `ENABLE_CLOUDFLARE_PAGES=true`（可选 `CLOUDFLARE_PROJECT_NAME`），再手动触发工作流。`.pages.dev` 在国内的可达性同样受网络影响，不保证稳定。

## 如何修改配置（自维护）

所有配置在 `config/` 下；改完提交到 `main`，下次 Action 自动生效。修改前建议先在本地执行 `pytest -q`，JSON/YAML 写错时 `config.py` 会给出明确错误，不会带着坏配置上线。

### 1. 事件日历 `config/events.yaml`

只登记你核实过的重大事件；`importance` 支持 `extreme`（极其重要，日期额外高亮）、`high`（重要）、`medium`（中等）、`low`（一般），日期/时间均为北京时间。文件已附带按官方日历核实的示例；新增时在 `events:` 下追加：

```yaml
events:
  - id: fed-fomc-2027-03
    date: "2027-03-18"
    time: "02:00"            # 可留空；跨夜请直接写北京时间
    title: "美联储 FOMC 公布利率决议"
    importance: extreme
    impact: "利率路径影响全球风险偏好，A股成长板块、黄金与汇率敏感行业波动可能放大。"
  - id: nvda-earnings-2027-q4
    date: "2027-02-25"
    time: ""
    title: "英伟达财报公布"
    importance: extreme
    impact: "全球 AI 算力资本开支预期可能变化，关注 A 股算力/光模块/服务器产业链传导。"
```

- 删除/修改事件直接编辑对应条目；不填事件就不标圆点。未核实的日期不要填。
- `time` 可留空；跨夜事件直接写北京时间对应日期时间。`impact` 是事件说明，不是投资建议。
- 看板会在近 15 日日期条为有事件的日期显示圆点；`extreme` 日期额外高亮，点击日期后可看等级、名称、时间与说明。事件随站点数据生成，改完等下次刷新、代码 push 或手动触发即可。注意日历条只展示“今天及之前 14 天”，未来事件会在日期进入该窗口后显示。

### 2. 细分板块标签 `config/sectors.json` 与行业 `config/industries.json`

- `config/sectors.json`：细颗粒度主题/板块字典，每个条目 `{"name": "CPO", "aliases": [...], "keywords": [...]}`。这些 `name` 是界面筛选、可视化表格和 AI 可用的标准板块名；可直接增删条目或补充同义词/关键词，例如新增 `"光刻机"`、`"商业航天"`。当前预置 33 个主题，包括 CPO、NPO、PCB、MLCC、光模块、AI算力、半导体、存储、新能源、医药、消费、地产、金融、军工等。
- `config/industries.json`：一级行业（如“半导体”“AI与算力”“汽车”）及其 `keywords`（匹配行业）和 `sectors`（该行业下的细分板块）。板块筛选 chip 来自这里与 `sectors.json`。
- 修改后重跑 `generate` 即可看到筛选变化；新名称也会进入 AI 提示词白名单，提示词不要写死列表。

### 3. 过滤纯个股琐事 `config/filter_rules.json`

- `enabled`：设为 `false` 可临时停用过滤（不建议长期关闭，否则信息流会重新出现减持/回购等公告）。
- `trivial_patterns`：Python 正则数组，命中视为琐事；`keep_patterns`：行业级重大影响证据（如“龙头”“产业链”“技术突破”“出口管制”“反垄断”“资本开支”等）。仅在命中琐事且没有 `keep_patterns` 证据时才过滤。
- `max_daily_news`（默认 40）与 `max_slot_news`（默认 10）控制进入库存/每时段数量；想多保留可调大，但会增加 AI 费用和页面信息量。
- 过滤结果与原因写入 `data/logs/briefing.log`；被过滤条目不调用 AI、不进看板、不推送。

### 4. 核心事实与 AI 字段提示词 `config/prompt.txt`

- 直接编辑角色、核心事实要求、重要度/影响等级、行业/板块/个股规则、传导逻辑、风险等段落。
- 核心事实要求：建议 50–80 字，硬性校验 40–140 字；必须独立生成、不能复述标题，必须交代事件主体 + 关键动作/结论 + 影响对象/方向；信息不足写“原文未披露具体措施/影响待确认”。
- 字段名（`core_fact`、`importance_level`、`direction`、`stocks`、`sector_impact`、`stock_impact`、`relevance`、`driver_event` 等）不要改，否则 JSON 校验不通过会降级规则摘要；程序还强制枚举、字数、方向、个股真实性和“不构成投资建议”等安全校验。

### 5. 运行参数 `config/settings.json`

- `display.calendar_days`=15、`today_top_n`=6、`industry_focus_limit`=36、`table_limit`=40。
- `ranking`：`importance_weight`、`authority_weight`、`category_bonus`、`policy_bonus`、`breaking_bonus`、`global_leader_bonus`、`strength_bonus`、`relevance_bonus`、`level_bonus`、`digest_top_n`（默认 8 条每日总结）。
- `ai`：`batch_size`=4、`max_batches_per_run`=8、`max_items_per_run`=32、`temperature`=0.2、`max_tokens`=3600、`timeout_seconds`=90、`max_summary_chars`。想省钱可把 `max_items_per_run` 调小（如 16）。
- `push`：`daily_summary_hour`=21（自动总结时点）、`top_n`=8、`max_pages`=2、`max_bytes`=3800（低于企业微信 4096 字节限制）、`timeout_seconds`=15。
- `dedupe`：`window_hours`=72、`title_similarity_threshold`=0.62、`min_title_chars`=8。
- 修改 JSON 后建议本地跑 `python -m pytest -q`，避免配置键名写错。

### 6. 信源、关键词、股票表与密钥

- **信源**：`config/sources.json`，含 `id/name/category/authority/type/enabled/max_items`、`url`、`filter_global` 和 HTML 选择器；`enabled:false` 停用。财联社使用公开电报接口、第一财经使用公开列表接口、证监会使用公开 JSON 接口、央行/发改委按 robots 规则跳过；详见文件内备注。不要绕过登录/付费墙，失败保留历史数据。
- **关键词**：`config/keywords.json`；可加政策、突发、利好/利空、全球影响关键词。
- **股票表**：`config/stock_map.json` 5586 只 A 股；更新用 `.\.venv\Scripts\python.exe scripts\build_stock_map.py`。
- **更换 DeepSeek Key**：仓库 **Settings → Secrets and variables → Actions → Secrets → DEEPSEEK_API_KEY → Update**。**更换模型/地址**：Variables 设置 `DEEPSEEK_MODEL` / `DEEPSEEK_BASE_URL`（`base_url` 不带 `/chat/completions`）。
- 密钥/Webhook 只放在 GitHub Secrets 或本地 `.env`，不进代码、不进公开 `site/`；公开 JSON 不含账号、Key、Webhook，错误信息已脱敏。

## 回滚与故障处理

### 回滚到旧版

最简单：在 GitHub Desktop 打开本项目 → **History** → 找到“第二阶段”提交（提交信息以 `feat:` 开头）→ 右键 **Revert commit** → **Push origin**。代码/配置文件的回滚推送会按上面的 `paths` 规则自动触发更新与部署；如果只想恢复看板数据、不重新抓取，也可到 **Actions → Update finance dashboard → Run workflow**，`mode=auto`、`push=false`、`preview=false` 手动生成并部署。若只改坏了某个配置，单独把该文件改回上一个版本并推送即可，不必整包回滚；回滚前可先复制一份 `data/news.db` 与 `config/` 作为备份。

### 常见问题

| 现象 | 可能原因 | 处理 |
|---|---|---|
| Actions 未在 08:00/12:00/18:00/21:00 准点启动 | GitHub `schedule` 队列延迟/丢弃 | 先看 Actions 最近运行；工作流每小时 `:25` 会补偿；也可手动 `Run workflow`。严格整点需外部定时器 |
| 看板仍是旧样式 | 最新代码还没推到 `main`、Pages 还没部署或浏览器缓存 | 看 Actions 最新运行是否绿色；确认站点 URL 正确；手机可强刷/清缓存；等待 1–2 分钟 |
| 每日总结没推送 | `WECOM_WEBHOOK_URL` 未配；21:00 之外；Webhook 群不是企业内部群；机器人被移除 | 在 Secrets 确认；页脚“推送预览”先验证内容；用 `push=true` 手动补发；看 Actions 日志“企业微信推送失败” |
| 外部群找不到群机器人入口 | 外部群不支持群机器人 | 新建企业内部群并添加机器人；不能直接推个人微信；替代方案见上文 |
| 看板全是规则摘要 | 未配置 Key、余额不足、AI 限流/校验失败 | 检查 Secret 和 DeepSeek 余额；看 Actions 日志 `AI 批次失败`/`AI 条目校验失败`；调低 `max_items_per_run`；规则摘要保证不空白 |
| 当日文章很少或利好表格为空 | 个股琐事被过滤；表格默认只显示 P0–P2；当前日期无数据 | 表格“重要程度”切到“全部级别”；看 `data/logs/briefing.log` 过滤原因；调 `filter_rules.json` 或 `max_slot_news`；切换有数据的日期 |
| 信源失败/为空 | 站点 robots 限制、临时不可用、RSS 窗口内无新条目 | 看“数据来源与运行状态”；保留上次成功数据；维护/停用对应源；不要绕过 robots 或登录 |
| `events.yaml` 不显示事件 | 日期不在近 15 日窗口；`importance` 不在 `extreme/high/medium/low`；YAML 格式错误 | 检查日期/缩进/引号与等级拼写；改完本地运行 `pytest -q` 或 `generate` 查看配置警告 |
| 分享按钮复制失败 | 非 HTTPS 或浏览器未授权剪贴板 | 手机/电脑直接复制地址栏链接；公网为 HTTPS，正常可用 |
| 想更新股票表 | 新股上市/更名 | 运行 `scripts/build_stock_map.py`，校验失败不会破坏旧表 |
| 定时 workflow 被自动禁用 | 仓库 60 天无活动 | Actions 页面点 **Enable workflow**；保持偶尔手动跑一次 |
| 表格/筛选项异常或配置改坏 | JSON/YAML 语法错误、字段改动 | 本地 `pytest -q` 快速定位；按“回滚”恢复上一版或只回退该文件 |

**日志位置**：本地 `data/logs/briefing.log`；GitHub Actions 页面每次运行日志；SQLite `runs` 表存每轮统计。日志和密钥不进 Git。

## 验收清单（对应用户第二阶段 10 条）

1. 紧凑头部 + 标题与更新时间：✅ 本地 390/1440px 实测无横向溢出（公网以部署后为准）。
2. 近 15 日日历可点任意日期、无数据/有数据状态明确：✅；事件支持 `extreme/high/medium/low`，已内置 10 条经核实的 2027 年日程，圆点/高亮/说明由单测与浏览器覆盖。
3. 频道为今日重要/国内/国际/利好表格 + 板块多选 + 搜索，已取消早晚报：✅。
4. 每日 8/12/18/21 四时段 cron + 补偿：✅ 工作流已配置；真实定时是否准点由 GitHub 平台决定。
5. 利好可视化表格字段完整、可筛选排序、移动横向滚动、无个股不编造：✅。
6. 纯个股琐事不进入信息流，行业级重大事项保留：✅ 规则 + 日志；边境案例可调规则。
7. 优先级/板块影响/个股影响有梯度并限流：✅ P0–P3、P0–P5、强中弱；`max_daily_news`/`max_slot_news`。
8. 移动优先专业财经 App 风格、一屏多条：✅ 本地移动端截图/自动检查通过。
9. 核心事实首屏可读、不复述标题、说清结论与为什么重要；企业微信推送也使用核心事实：✅ 提示词、硬校验与推送模板已实现；AI 已缓存旧条目会在下轮新数据中更新。
10. 每条带“不构成投资建议”、不编造个股代码、不暴露密钥：✅ 校验 + 测试 + 公开站点只读。

## 还需要你配合的最小事项

公开看板已上线；AI Key 已配。唯一可选但尚未完成的是**真实企业微信推送**：

1. 按上文“企业微信群机器人 Webhook”在企业微信**内部群**创建机器人。
2. 到 https://github.com/beandarryl379/news-Lanfanger 的 **Settings → Secrets and variables → Actions → Secrets** 新增 `WECOM_WEBHOOK_URL`（只在 GitHub 网页填写，不要发到聊天/截图）。
3. 打开 **Actions → Update finance dashboard → Run workflow**：`mode=auto`、`push=true`、`preview=false`，点 **Run workflow**；在群里确认收到每日总结。如失败，把 Actions 运行链接或报错日志发我。

未配置 Webhook 时，看板仍会自动更新；你可以在页脚“推送预览”查看如果推送会发送的完整内容。
