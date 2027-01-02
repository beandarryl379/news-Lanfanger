# A股财经情报看板

一个公开只读、电脑/手机自适应的财经资讯看板：每天北京时间 **09:00 / 21:00** 自动采集国内重大财经新闻、行业进展及可能影响 A 股的全球事件，去重聚类后生成「核心事实 + 方向 + 有利行业/板块 + 关联个股 + 传导逻辑 + 强度 + 置信度 + 风险」的结构化解读，并把早晚报摘要推送到企业微信群机器人。

> 本项目只做公开资讯聚合与解读，不提供买卖点、目标价或收益承诺，**不构成投资建议**。没有明确对应个股时显示“未明确对应个股”，不编造股票代码。

![桌面端预览](docs/preview-desktop.png)
![移动端预览](docs/preview-mobile.png)

## 当前上线状态（2027-01-02 18:55 北京时间）

- **公开看板（可直接分享给电脑/手机）**：https://beandarryl379.github.io/news-Lanfanger/
- **GitHub 仓库**：https://github.com/beandarryl379/news-Lanfanger
- **定时与部署**：GitHub Actions 工作流 `Update finance dashboard` 最新成功 run #4 id `53267342387`：原定 2027-01-02 09:00 的定时任务被 GitHub 队列延迟到 15:39 才实际启动，15:40 生成数据、15:41 完成 GitHub Pages 部署；这是 GitHub `schedule` 平台延迟，不是代码或密钥故障。看板随后已自动更新到 **2027-01-02 15:40**。GitHub Pages 已开启，Source 为 GitHub Actions；仓库已改名为 `news-Lanfanger`，新公网链接已实测 HTTP 200，原 `a-share-briefing` 链接已返回 404。
- **防漏更保障**：工作流在每天 09:00 / 21:00（北京时间）主定时之外，增加了每小时第 25 分的补偿检查；若最新应出早晚报已生成则跳过，只有确实漏更时才补跑，因此不会重复扣 AI 费用、重复推送或重复提交。手动触发始终执行。
- **AI 状态**：`DEEPSEEK_API_KEY` 已配置并接通真实 DeepSeek；最新 run #4 成功生成 **116 条 AI 深度解读**（共 217 条分析，其余 101 条暂为规则摘要），数据时间 2027-01-02T15:40:55+08:00。部分信源因 robots 协议或临时不可用失败，运行状态为 `partial`，但已保留成功数据并正常发布，没有编造个股。
- **微信推送状态**：WeCom 推送代码、Markdown 分页与失败日志均已实现并通过单测；用户当前采用手动打开公开链接查看，`WECOM_WEBHOOK_URL` 不是必填项，真实微信推送尚未配置与验收。未配置时看板照常更新，只跳过推送。

## 阶段交付状态（如实说明）

| 项目 | 状态 |
|---|---|
| 阶段 1 数据采集、去重、规则解读、静态看板 | ✅ 本地与公网均真实抓取并跑通：本次线上全量运行生成 179 条事件/分析（189 篇窗口内资讯）；22 个配置信源中 17 个启用（14 个成功、1 个暂无新内容、2 个因 robots.txt 限制失败），另 5 个因合规或稳定性原因已停用 |
| 阶段 2 DeepSeek 接入 | ✅ 真实 DeepSeek 已接通：run #3 生成 76 条结构化 AI 解读、4 条校验失败降级；批处理、严格 JSON 校验、缓存与限额均按设计运行 |
| 阶段 3 定时任务 + 推送 + 公网部署 | ✅ 仓库、Actions 定时工作流、GitHub Pages 公网部署均已完成并成功运行（含一次真实 schedule 触发，但被平台延迟约 6 小时 39 分，已加补偿检查）；WeCom 推送代码与测试完成；⚠️ `WECOM_WEBHOOK_URL` 尚待确认，真实微信推送待验收 |
| 阶段 4 优化 | ✅ 45 项单元测试、31 项本地浏览器自动检查与公网桌面/手机渲染验证通过；真实 AI 输出已复核；已上线 AI 额度优先保障今日重点、漏更补偿检查等优化 |

**当前已验证结果**：`pytest -q` 45 项全部通过；无头 Chrome 桌面与移动端检查 31 项全部通过；本地与公网站点控制台均无报错；真实 DeepSeek 已在 GitHub Actions 中成功调用并生成结构化解读。真实企业微信推送仍待配置 Webhook 后验收。

**可选未完成项**：自动微信推送尚未配置，不影响看板使用；如以后需要，在 GitHub 仓库填入 `WECOM_WEBHOOK_URL`，然后触发工作流并把 `push` 选为 `true` 验收即可。仓库改名后，若曾在 Variables 里手动设置过 `DASHBOARD_URL`，需同步改为 `https://beandarryl379.github.io/news-Lanfanger/`；未设置过则无需处理，工作流会自动取新仓库名。

## 功能一览

- **资讯采集**：财联社重点电报/公告/电报、第一财经、证券时报、上海证券报、中国证监会（公开 JSON 接口）、财政部、国家外汇管理局、国家统计局、美联储、SEC、CNBC、MarketWatch、WSJ 等。每个信源独立超时与异常隔离；RSS 优先，HTML 补充；遵守 robots.txt，不抓登录/付费墙内容。央行、发改委当前被站点 robots.txt 禁止抓取，已按合规要求跳过并保留失败状态。
- **去重聚类**：URL 归一化去重 + 标题相似度（默认 0.62）+ 72 小时时间窗；同一事件合并来源列表，保留主链接。
- **专家视角解读**：核心事实（≤40 字）、方向（利好/利空/中性/混合）、行业、板块、个股及理由/置信度、2–3 句传导逻辑、强度、置信度、风险/利空方向、免责声明。
- **个股防编造**：AI 返回的股票代码不直接采用，必须能在本地 5586 只 A 股代码表中校验，并同时通过名称消歧校验；“中国银行业”“中国电影市场”等普通词组、其他公司全称中的子串（如“杭州晶华微电子”中的“华微电子”）、正文中仅作为数据来源出现的机构名都不会被当成关联个股。规则摘要只关联标题中明确出现的公司名或正文中明确标注的股票代码；AI 与规则路径共用同一套检测器，宁可少关联也不错误荐股。
- **排序**：政策/监管/央行/交易所公告优先，其次行业数据/公司公告/媒体评论，突发关键词加权；早晚报按重要度取 Top 15 并按行业分组。
- **看板**：今日重要、早报、晚报、全部资讯、搜索、方向/行业/板块/个股筛选、详情展开、来源状态与更新时间、免责声明；状态写入 URL 便于分享。
- **推送**：企业微信群机器人 Markdown；定时任务自动推送，手动触发默认不推送；超长按 UTF-8 字节分页/截断；失败写日志且不阻塞看板更新。
- **容错**：抓取失败保留历史数据并显示上次成功更新时间；AI 批次失败降级为规则摘要；校验失败条目记为 `rule_failed`，后续不重复计费；公开站点错误信息脱敏。

## 一页实施计划与目录

完整版见 [docs/plan.md](docs/plan.md)。核心目录：

```text
app/                  Python 后端：采集、去重、AI、规则摘要、SQLite、静态生成、本地 API、企业微信
config/               信源、关键词、行业板块、提示词、运行参数、A股代码表
web/                  看板源码：index.html / styles.css / app.js / favicon.svg
site/                 构建产物（可直接部署的静态站点）
data/news.db          SQLite 数据库（保留最近 30 天；不包含日志文件）
tests/                pytest 测试
scripts/              更新股票代码表的脚本
.github/workflows/    GitHub Actions 定时与手动触发、Pages 部署、可选 Cloudflare 镜像
docs/                 实施计划与预览截图
```

## 本地运行（不想装环境可跳过，直接看下方 GitHub 部署）

需要 Python 3.11+（推荐 3.12）。在项目根目录打开 PowerShell：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:PYTHONIOENCODING='utf-8'

# 1) 不需要 AI Key 也能跑通：真实采集 + 规则摘要 + 生成静态看板
.\.venv\Scripts\python.exe -m app.cli run --mode full --no-ai

# 2) 只生成看板，最快
.\.venv\Scripts\python.exe -m app.cli generate --mode full

# 3) 启动本地预览（含只读 API）
.\.venv\Scripts\python.exe -m app.cli serve --host 127.0.0.1 --port 8000
```

浏览器打开 `http://127.0.0.1:8000/`，API 文档在 `http://127.0.0.1:8000/api/docs`。按 `Ctrl+C` 停止。

纯静态预览也可以直接双击 `site/index.html` 不一定能加载 `data.json`（浏览器本地文件限制），推荐始终用 `serve` 或任意静态服务器。

运行测试：

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

### 没有 DeepSeek API Key 怎么办

**没有 Key 也可以正常使用。** 看板已上线并按北京时间 09:00 / 21:00 自动更新，未配置 `DEEPSEEK_API_KEY` 时会自动使用规则摘要：每条资讯仍有核心事实、方向、行业/板块、个股关联、逻辑、强度、置信度与风险，只是不调用大模型，页面会明确标注“规则摘要模式”。

如果希望启用 AI 深度解读，需要自己注册 DeepSeek 开放平台账号并创建 API Key：

1. 打开 https://platform.deepseek.com ，按页面提示注册/登录（这是 DeepSeek 官方平台，账号与充值只有你本人能操作）。
2. 按平台页面提示完成所需认证，并在账户余额页面确认是否有可用余额。DeepSeek API 是按量计费的付费服务，不承诺免费额度；是否赠送、最低充值金额、支付方式和最新单价以平台页面为准，不会自动续费。
3. 打开 https://platform.deepseek.com/api_keys ，点击 **创建 API key**，名称可填 `a-share-briefing`；创建后立即复制保存（完整 Key 通常只显示一次）。
4. 回到 GitHub 仓库的 **Settings → Secrets and variables → Actions → Secrets → New repository secret**，Name 填 `DEEPSEEK_API_KEY`，Secret 粘贴刚才的 Key，点击 **Add secret**。不要发到聊天、Issue 或截图里。
5. 打开仓库 **Actions → Update finance dashboard → Run workflow**，`mode=auto`、`push=false` 先测试 AI 解读；成功后看板“解读覆盖”会出现 AI 条数。

按当前项目的限额（每轮最多 40 条、批大小 4、最多 10 批）和官方 `deepseek-flash` 按量价格，费用通常很低，但实际以你的行情、输入输出长度和平台账单为准。模型名默认已设为当前官方文档列出的 `deepseek-flash`；如果 DeepSeek 以后调整模型名，在仓库 **Settings → Secrets and variables → Actions → Variables** 新增或修改 `DEEPSEEK_MODEL` 即可，无需改代码。

**如果不想付费**：可以继续使用现在的规则摘要模式，或以后换用其他提供免费试用的 OpenAI 兼容服务——需要该服务提供一个 API Key；在仓库 **Variables** 设置 `DEEPSEEK_BASE_URL` 为该服务的接口地址（不要带 `/chat/completions`）、`DEEPSEEK_MODEL` 为对应模型名，并在 **Secrets** 填 `DEEPSEEK_API_KEY`。不同服务对 JSON 模式的兼容性不同，是否免费、额度和稳定性由该服务决定；推荐先用 `push=false` 测试，不合用时再换回规则模式。

### 本地配置 DeepSeek（可选）

复制 `.env.example` 为 `.env`，填入：

```dotenv
DEEPSEEK_API_KEY=你的Key
DEEPSEEK_BASE_URL=https://api.deepseek.com
DEEPSEEK_MODEL=deepseek-flash
WECOM_WEBHOOK_URL=你的企业微信群机器人Webhook
DASHBOARD_URL=http://127.0.0.1:8000
```

`.env` 已被 `.gitignore` 忽略，不会进仓库。获得 Key：登录 `https://platform.deepseek.com` → 左侧 **API keys** → **创建 API key** → 复制并妥善保存（只显示一次；账户需有可用余额）。然后重新运行：

```powershell
.\.venv\Scripts\python.exe -m app.cli run --mode full
```

## 部署到公网（GitHub Pages，免费）

> **当前项目已完成部署，无需重复操作。** 实际看板：https://beandarryl379.github.io/news-Lanfanger/ 。以下步骤用于重建、迁移或改为部署到你自己的 GitHub 账号；当前仓库已发布，第 1 步已完成，第 2 步已开启，可直接从第 3 步配置密钥开始。全程网页/桌面客户端点击，不需要写代码。

### 第 1 步：把代码放进 GitHub 仓库

最简单的方法是用 **GitHub Desktop**（会自动带上 `.github` 隐藏目录）：

1. 下载安装 `https://desktop.github.com/`，打开后点击 **Sign in to GitHub.com** 登录（没有账号先到 `https://github.com/signup` 注册）。
2. 点击 **File → Add local repository…**，选择本项目文件夹 `D:\ds工作区（重要）\财经推送`。
3. 如果提示不是 Git 仓库，点击 **create a repository**；Name 填 `a-share-briefing`，保持本地路径不变，点击 **Create Repository**。
4. 点击上方 **Publish repository**；取消勾选 **Keep this code private**（必须是公开仓库，免费 Pages 才能公开访问）；点击 **Publish repository**。
5. 浏览器打开 `https://github.com/<你的用户名>/a-share-briefing` 应能看到文件。

> 仓库名可以自定，下面的链接和设置按你的实际用户名/仓库名替换。也可以在 GitHub 网页新建公开仓库后，用 GitHub Desktop 发布到该仓库。

### 第 2 步：开启 GitHub Pages（Source 选 GitHub Actions）

1. 仓库页面顶部点击 **Settings**。
2. 左侧点击 **Pages**。
3. **Build and deployment → Source** 选择 **GitHub Actions**（不要选 Deploy from a branch）。
4. 不需要选模板，等下一步手动运行工作流即可。

### 第 3 步：配置 Secrets 与 Variables

仓库页面 → **Settings** → 左侧 **Secrets and variables** → **Actions**。

在 **Secrets** 标签下点 **New repository secret**，逐条添加（名称严格区分大小写）：

| Secret 名称 | 值 | 是否必须 |
|---|---|---|
| `DEEPSEEK_API_KEY` | DeepSeek API Key | 想要 AI 解读则必须；不填看板仍可运行，只是全部使用规则摘要 |
| `WECOM_WEBHOOK_URL` | 企业微信群机器人 Webhook 完整地址 | 想要微信推送则必须；不填则每次跳过推送并记录日志 |

在 **Variables** 标签下点 **New repository variable**（可选）：

| Variable 名称 | 值 | 说明 |
|---|---|---|
| `DEEPSEEK_BASE_URL` | `https://api.deepseek.com` | 不填默认就是官方地址 |
| `DEEPSEEK_MODEL` | `deepseek-flash` | 不填默认就是该模型；DeepSeek 以后改模型名时可在这里覆盖 |
| `DASHBOARD_URL` | `https://<用户名>.github.io/<仓库名>/` | 推送里的看板链接；不填会按 GitHub Pages 规则自动推导；以后绑定自定义域名/Cloudflare 镜像时改成公网地址 |
| `ENABLE_CLOUDFLARE_PAGES` | `true` | 只有启用 Cloudflare 镜像时才填，见下文 |

> 提醒：GitHub 网页上 Secrets 填写后不可再查看，只能更新；不要把 Key/Webhook 粘贴到 Issue、代码或聊天截图里。

### 第 4 步：手动触发一次（先不推送）

1. 仓库页面顶部点击 **Actions**。
2. 左侧点击工作流 **Update finance dashboard**。
3. 右侧点击 **Run workflow**。
4. 下拉选项中：Branch 选默认分支（通常是 `main`）；`mode` 选 `full`（全量测试，处理最近 30 天）；`push` 选 `false`（本次不推送）。
5. 点击绿色 **Run workflow**。
6. 等待页面出现这次运行记录：`update` 任务绿色 → `deploy` 任务绿色；总耗时第一次通常 3–10 分钟（AI 处理时更久）。

当前仓库已成功运行过，实际地址为：

```text
https://beandarryl379.github.io/news-Lanfanger/
```

如果你把仓库改名或迁移到自己的账号，成功后打开：

```text
https://<你的用户名>.github.io/<仓库名>/
```

如果仓库名是 `<你的用户名>.github.io`，链接是 `https://<你的用户名>.github.io/`。链接可直接发给别人，公开只读，不展示任何密钥。

### 第 5 步：测试企业微信推送

先按下一节创建好企业微信群机器人和 Webhook，并已填入 Secret。然后：

1. **Actions → Update finance dashboard → Run workflow**。
2. `mode` 选 `auto`，`push` 选 **`true`**。
3. 点击 **Run workflow**。

成功条件：Actions 绿色；群机器人收到带标题、Top 条目、方向/行业、看板链接和免责声明的 Markdown 消息（超过一页会分页，最多 2 页并提示查看看板）；看板页脚“企业微信推送”状态显示成功时间。若推送失败，查看 Actions 运行日志或 `data/logs/briefing.log`，不会阻塞看板更新。

## 创建企业微信群机器人 Webhook

1. 打开企业微信（手机或电脑客户端）→ 进入一个**企业内部群**（群机器人只支持企业微信内部群，不支持外部群/个人微信群）。
2. 群聊右上角 **…**（或群设置）→ **群机器人** → **添加机器人** → **新创建一个机器人**。
3. 填写机器人名字（例如“财经情报助手”）→ 点击 **添加**。
4. 复制生成的 **Webhook 地址**（形如 `https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=...`）。
5. 粘贴到 GitHub 仓库的 `WECOM_WEBHOOK_URL` Secret。

安全提示：Webhook 地址等同于发言凭证，泄露后任何人都能往群里发消息；不要写进代码/截图。怀疑泄露时在企业微信里删除该机器人并重建，再更新 Secret。

### 推送到个人微信：可行方案、限制与风险

- **企业微信群机器人不能直接私聊或推送到个人微信**。它只能发到企业微信内部群；外部群（有个人微信成员的群）不支持添加群机器人，因此不存在“填个 Webhook 就推到个人微信”的官方方式。请使用企业微信接收推送，或让群内同事转发。
- **可行的官方替代（本 MVP 未实现，需要额外授权和开发）**：注册企业微信并创建**自建应用**，把接收人加入应用可见范围；接收人在微信中关注“微信插件/企业微信插件”后，自建应用的应用消息可以出现在个人微信里。它需要企业管理员提供 `CorpID`、`AgentId`、应用 `Secret`，并配置可信 IP/应用可见范围，受企业微信与微信插件策略、额度、展示形式限制。需要的话我可以在你提供这些信息后增加一个适配器。
- **不推荐的野路子**：`itchat`、`Wechaty` 等非官方个人微信机器人依赖逆向/网页协议，有**封号、掉线、消息延迟、协议随时失效**风险，且违反微信使用规范，不应作为稳定生产方案；本项目不采用。
- **其他替代**：邮件（SMTP）、ServerChan/PushPlus 等第三方推送服务、钉钉/飞书群机器人。它们各有额度、实名、隐私与可靠性限制，也需要额外适配；其中第三方服务可能收费或采集内容，敏感信息需谨慎评估。

## 定时任务说明

- Workflow 文件：[.github/workflows/update-dashboard.yml](.github/workflows/update-dashboard.yml)
- 主 cron：`0 1,13 * * *`（UTC）= 北京时间每天 **09:00** 与 **21:00**；补偿 cron：`25 * * * *`（每小时第 25 分检查一次是否漏更）。
- **GitHub Actions 的定时不是准点保证**：高峰期可能延迟几分钟到几小时，甚至丢弃，这是平台限制；2027-01-02 的 09:00 档就被延迟到 15:39 才启动。现在 `preflight` 任务会读取 `site/data.json` 的 `generated_at`，与最近应生成的 09:00/21:00 档期比较：已经生成则直接跳过主任务，确实漏更才补跑；手动触发永远执行。若恰好遇到 GitHub 短时故障，仍可能晚于整点，需要严格整点只能外接定时器（不在本免费方案内）。
- 定时运行按当前北京时间自动取最近一个早晚报：早报覆盖前一日 21:00（含）至当日 09:00（不含）；晚报覆盖当日 09:00（含）至 21:00（不含）。
- 仓库连续 60 天无任何提交活动时，GitHub 可能自动禁用定时工作流；在 Actions 页面点 **Enable workflow** 即可恢复。
- 手动触发可随时用 `mode=full` 做全量；手动触发默认 `push=false` 不打扰群，也支持按需推送。

## 如何修改配置

所有配置都在 `config/` 下，改完提交即可，GitHub Actions 下次运行自动生效；不需要改代码。

### 1. 修改信源 `config/sources.json`

每个信源关键字段：

```json
{
  "id": "unique_id",
  "name": "显示名称",
  "category": "domestic | official | disclosure | global",
  "authority": 4,
  "type": "cls_api | yicai_api | csrc_api | rss | html",
  "enabled": true,
  "max_items": 20
}
```

- `enabled` 改为 `false` 即停用；`authority` 1–5，越高越优先。
- RSS 源填 `url`，可加 `"filter_global": true`（只保留可能影响 A 股的关键词内容）。
- HTML 源填 `url`、`item_selector`、`link_selector`、`title_selector`、`summary_selector`、`date_selector` 等；CSS 选择器需对应目标页面结构，站点改版后可能需要更新。
- 财联社使用公开电报接口（不走公共 RSSHub，稳定性更好）；第一财经使用公开列表接口。
- 中国证监会使用其官网栏目页调用的公开 JSON 接口（`csrc_api`，无需登录、不绕过 robots），优先采用接口返回的北京时间展示字段；页面改版导致接口失效时会在看板显示失败并保留其他来源数据。
- 财政部、国家外汇管理局使用官网静态列表 HTML；WSJ 的公开 RSS 当前返回的条目均早于 30 天时间窗，因此显示为空，不是程序故障。
- 当前有 5 个信源因不稳定/页面结构变化/会混入导航临时禁用，`config/sources.json` 内有备注；启用前建议先手动运行一次查看日志，确认没有大量无关条目。

### 2. 修改关键词 `config/keywords.json`

可调整：`policy_keywords`（政策）、`strong_policy_keywords`（高优先政策）、`breaking_keywords`（突发）、`positive/strong_positive`、`negative/strong_negative`、`global_impact_keywords`（过滤全球事件）。中英文均可，按数组添加。

### 3. 修改行业/板块 `config/industries.json`

每个行业包含 `name`、`keywords`（匹配行业）、`sectors`（可选板块）。可新增行业/关键词/细分板块，Prompt 会自动把当前行业名列表带给 AI。改完重启/重新运行即可。

### 4. 修改 AI 提示词 `config/prompt.txt`

可直接编辑器打开修改角色、分析要求、字段说明和“不编造个股”等约束。**注意**：程序仍会强制校验输出字段、方向枚举、字数与个股真实性，提示词不能绕过这些安全校验。建议保留 JSON 字段名不变，否则会触发规则降级。

### 5. 修改排序、AI 限额、推送设置 `config/settings.json`

- `ranking`：重要度/权威度权重、类别奖励、政策与突发奖励、早晚报 Top N（`digest_top_n`）。
- `ai`：`batch_size`（默认 4）、`max_batches_per_run`（默认 10）、`max_items_per_run`（默认 40）、`max_summary_chars`、`model`、`max_tokens`。想省钱可把 `max_items_per_run` 调小，如 12。
- `push`：`top_n`、`max_pages`、`max_bytes`（不超过 4096 字节）、超时时间。
- `dedupe`：标题相似度阈值、时间窗。

### 6. 更换 DeepSeek Key / 更换企业微信 Webhook

- **DeepSeek Key**：仓库 **Settings → Secrets and variables → Actions → Secrets → DEEPSEEK_API_KEY → Update**，粘贴新 Key 保存；无需改代码或重新部署。
- **企业微信 Webhook**：按前文重建机器人并复制新 Webhook，到同一处点 `WECOM_WEBHOOK_URL → Update` 保存。旧机器人建议删除。
- 本地更换：修改 `.env` 后重新运行即可。

### 7. 更新股票代码表（可选，季度级维护）

`config/stock_map.json` 当前含 5586 只 A 股映射（标准代码/交易所 + 名称 + 别名）。有新 IPO 或更名时可运行：

```powershell
.\.venv\Scripts\python.exe scripts\build_stock_map.py
```

该脚本从公开行情列表拉取代码与名称；失败时可继续使用旧表，不会影响看板启动。

## 国内访问不稳定时的 Cloudflare Pages 镜像

GitHub Pages 在国内部分网络/地区可能较慢或间歇不可用。可选 **Cloudflare Pages** 做镜像，工作流已经内置可选部署任务（默认关闭）：

1. 注册/登录 `https://dash.cloudflare.com`。
2. 左侧 **Workers & Pages → Create（或 Create application）→ Pages**。先创建一个 Direct Upload 项目（名字例如 `a-share-briefing`），用于承载后续自动部署。
3. 右上角头像 → **My Profile → API Tokens → Create Token → Create Custom Token**：权限选 **Account → Cloudflare Pages → Edit**，账号资源选你的账号，创建后复制 Token。
4. 在 Cloudflare 控制台 URL 或账号首页复制 **Account ID**。
5. 回到 GitHub 仓库 **Settings → Secrets and variables → Actions**：
   - Secrets 新增 `CLOUDFLARE_API_TOKEN`、`CLOUDFLARE_ACCOUNT_ID`。
   - Variables 新增 `ENABLE_CLOUDFLARE_PAGES=true`；可选 `CLOUDFLARE_PROJECT_NAME=a-share-briefing`（不填默认此名）。
6. 重新手动触发工作流（`push=false` 即可）。`update` 成功后会出现 `cloudflare` 任务；成功后访问 `https://<项目名>.pages.dev`。
7. 想要更稳定/好记的地址：Cloudflare 项目 → **Custom domains → Set up a custom domain**，把自有域名接入；然后把 GitHub 的 `DASHBOARD_URL` 改成该地址，推送里的链接才会指向它。

说明：`cloudflare` 任务独立于 `deploy`，失败不会阻塞 GitHub Pages；它是额外镜像，不替代主站。`.pages.dev` 在国内的可达性也受网络与地区影响，不能保证；若有自有域名可绑自定义域名并测试目标网络。Cloudflare Pages 免费额度很高，个人财经看板流量完全够用；具体限制以 Cloudflare 官网当前政策为准。

## 常见故障排查

| 现象 | 可能原因 | 处理 |
|---|---|---|
| Actions 里 `update` 成功但 `deploy` 失败 | Pages Source 未设为 GitHub Actions，或仓库 Pages 未开启 | Settings → Pages → Source 选 GitHub Actions；确认仓库公开；重跑工作流 |
| 看板显示“抓取失败”或很旧的时间 | 个别信源临时不可用/反爬；流水线保留了上次数据 | 打开看板“信源状态”查看哪个源失败；等待下轮重试或调整/禁用该源；不影响其他来源 |
| 看板全部是“规则摘要” | 未配置 `DEEPSEEK_API_KEY`、Key 余额不足或 AI 调用失败 | 检查 Secret 名称与 Key；查看 Actions 日志里的 `AI 批次失败`/`AI 条目校验失败`；看板仍保留规则摘要 |
| DeepSeek 报 401/402/429 | Key 无效、余额不足、限流或额度受限 | 到 DeepSeek 平台检查 Key 与余额；调小 `max_items_per_run`、`batch_size`，下轮会自动重试批次级失败的规则摘要 |
| AI 解读被降级且不再变化 | 该条 AI 输出未通过校验，已标记 `rule_failed` 避免重复扣费 | 如需重试，你可在本地删除该事件对应的 `analyses` 行（需谨慎），或等待聚类发生变化；正常情况建议保留（规则摘要仍可用） |
| 企业微信没收到消息 | Secret 未填、Webhook 错误、机器人被移出群/删除、内容超限 | 检查 `WECOM_WEBHOOK_URL`；在企业微信确认机器人在群内；看 Actions 日志的 `企业微信推送失败` 或页脚推送状态；手动用 `push=true` 重试 |
| 看板上没有“AI 解读”字样 | 本轮 AI 额度用尽或 Key 未配置，剩余条目为规则摘要 | 看板顶部/卡片会标记“规则摘要”；下轮会按重要度优先继续处理尚未 AI 的条目 |
| 国内打开 GitHub Pages 很慢/打不开 | 网络可达性问题 | 使用上文 Cloudflare Pages 镜像或自定义域名；也可用其他静态托管镜像 `site/` 目录 |
| 手动触发的“Run workflow”按钮灰色 | 没有仓库写权限（非仓库管理员/协作者）或 fork 仓库 | 用仓库管理员账号操作；fork 仓库默认禁用工作流，需在 Actions 页面确认启用 |
| 定时任务未准点执行 | GitHub Actions 定时队列延迟或丢弃、仓库 60 天无活动被禁用 | 工作流已增加每小时 `:25` 的漏更补偿检查；若仍长时间未更新，先看 Actions 最近运行是否成功；在 Actions 页面确认工作流已启用；要求严格整点需外部定时器（不在本免费方案内） |
| Windows 本地运行报 `Activate.ps1` 无法加载 | PowerShell 执行策略限制 | 不要激活脚本，直接使用 `.\.venv\Scripts\python.exe` 执行命令（本 README 全部这样写） |
| pip 安装很慢 | 默认源网络问题 | 可在 `pip install` 后加 `-i https://pypi.tuna.tsinghua.edu.cn/simple` |

**日志位置**：本地 `data/logs/briefing.log`；GitHub Actions 页面每次运行的日志；数据库 `runs` 表保存每轮状态统计（`update` 步骤会把数据库提交回仓库，日志文件不入库）。

**安全边界**：`.env`、日志、Webhook、DeepSeek Key 不进 Git、不进 `site/`、不进前端 JSON；公开站点只包含展示字段；错误信息会脱敏。API Key 只在服务端调用 DeepSeek 时使用。

## 验收清单映射

1. 公网链接：已上线并在公网实测 `https://beandarryl379.github.io/news-Lanfanger/`，桌面 1440px 与手机 390px 均可打开、真实渲染、可分享；公开只读，不展示密钥。
2. 每天 09:00/21:00 更新 + 微信摘要：Actions 主 cron `0 1,13 * * *` 与每小时漏更补偿检查已随默认分支生效，schedule 真实触发过一次（被 GitHub 延迟约 6 小时 39 分，随后自动更新并部署成功）；WeCom 推送代码与测试已完成；仍需配置 `WECOM_WEBHOOK_URL` 才能收到真实微信推送。
3. 每条资讯核心事实与行业/板块/个股解读：已实现；无明确个股显示“未明确对应个股”；测试与真实数据审计覆盖 AI 编造代码拦截、本地表回填、全称子串/歧义名称/数据来源名误关联拦截。
4. 行业、板块、个股、关键词筛选与搜索：已实现，移动端折叠筛选面板；浏览器自动检查通过。
5. 更新时间、来源链接、免责声明：看板页头/页脚、卡片详情与推送均包含。
6. 抓取或 AI 失败有日志、不空白：单元测试 + 手工故障模拟覆盖；失败保留上次数据。
7. 最终交付说明：本 README 覆盖配置、改信源/关键词/提示词、手动触发、更换 Webhook、Cloudflare 备选与故障排查。

## 我需要你配合的最小事项

仓库、看板与真实 AI 解读已经上线。我无法代替你登录企业微信后台创建机器人或替你保存私人密钥；微信推送是可选项，只有需要接收群消息时才需要做以下操作：

1. 打开 https://github.com/beandarryl379/news-Lanfanger → **Settings → Secrets and variables → Actions**，在 **Secrets** 中新增 `WECOM_WEBHOOK_URL`（密钥只在 GitHub 网页里填写，不要发到聊天或截图里；`DEEPSEEK_API_KEY` 已配置，无需重复添加）。
2. 打开仓库 **Actions → Update finance dashboard → Run workflow**：Branch `main`，`mode` 选 `auto`，`push` 选 `true`，点击 **Run workflow**。
3. 等待 `Collect, analyze, build and commit` 与 `Deploy to GitHub Pages` 都变绿，并在企业微信群确认收到早晚报摘要。若任何步骤报红，把运行链接或报错日志发我继续排查。

即使不配置微信推送，公开看板也会继续按早晚报时间自动更新；本项目的本地版本也可用 `python -m app.cli serve` 查看。
