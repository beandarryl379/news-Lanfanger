# A股财经情报看板 · 一页实施计划

## 1. 需求复述

做一个公开只读、电脑和手机都能打开的财经资讯看板：每天北京时间 09:00 和 21:00 自动抓取国内重大财经新闻、行业进展及影响全球金融的重大事件，去重合并后由 AI 提取核心事实，并从专业投研视角解读方向、利好行业/板块、关联个股及传导逻辑、强度和风险。没有明确对应个股时绝不编造代码或强行荐股。看板支持搜索、筛选、详情展开、来源和更新时间显示，并带免责声明。摘要通过企业微信群机器人推送；定时任务、数据存储、部署全部使用免费额度，不购买服务器、不搭建复杂数据库。

## 2. 技术选型（不过度设计）

- **采集**：Python `requests` + `BeautifulSoup` + `xml.etree`，每个信源独立线程、独立异常隔离。
- **存储**：单个 SQLite 文件 `data/news.db`，保留 30 天；另输出静态 JSON 和站点文件。
- **AI**：DeepSeek `deepseek-flash`，OpenAI 兼容的 `/chat/completions`，JSON 模式；批处理、缓存、每轮限额，校验失败自动降级为规则摘要。
- **看板**：原生 HTML/CSS/JS，无框架、无构建步骤；`site/data.json` 驱动。
- **服务**：仅本地预览用 FastAPI 提供只读 API + 静态文件；线上纯静态，不需要常驻服务器。
- **推送**：企业微信群机器人 Webhook，Markdown，按 UTF-8 字节限制分页/截断。
- **自动化**：GitHub Actions，`cron: 0 1,13 * * *`（UTC）对应北京时间 09:00/21:00；`workflow_dispatch` 支持手动全量。
- **部署**：GitHub Pages（官方 Actions 部署）；Cloudflare Pages 可作为国内访问备选镜像。

## 3. 数据流

```
config/*.json + prompt.txt
        │
        ▼
fetchers.fetch_all() ──► 每个源独立结果；失败/空结果写日志
        │
        ▼
SQLite articles（30 天）
        │
        ▼
dedupe.cluster_articles() ──► 按 URL + 标题相似度 + 72 小时时间窗聚类
        │
        ▼
fallback.build_rule_analysis() ──► 先给每条事件一份规则摘要
        │
        ▼
DeepSeekClient.analyze_batch() ──► 只处理尚未 AI 解读的高优先级事件
        │                            批大小 4、每轮最多 40 条、最多 10 批
        ▼
SQLite events / analyses / runs / meta
        │
        ├──► digest.build_digests() ──► 今日重要、早报、晚报、全量
        │
        ├──► generator.generate_site() ──► site/index.html + data.json + 静态资源
        │
        └──► wecom.push_digest() ──► 企业微信 Markdown（仅定时或 --push always）
```

## 4. 分阶段交付与验收

| 阶段 | 内容 | 本地验收方式 | 当前状态 |
|---|---|---|---|
| 1 数据 + 静态看板 | 源配置、抓取、去重聚类、SQLite、规则摘要、静态站点、搜索筛选 | `python -m app.cli run --mode full --no-ai`，本地预览 `python -m app.cli serve --port 8765` 后打开 `http://127.0.0.1:8765` | 已完成，最新全量真实抓取生成 176 条事件、17 个启用信源（14 成功、1 空、2 被 robots 拒绝） |
| 2 DeepSeek | 批处理、严格 JSON 校验、个股代码二次校验、缓存、失败降级 | 配置 Key 后运行；`pytest -q` 覆盖校验、缓存与降级 | 代码和测试已完成；待提供真实 Key 做线上实测 |
| 3 自动化 + 推送 + 部署 | Actions 定时、手动触发、Pages 部署、Cloudflare 备选、企业微信推送 | Actions 运行成功、收到测试推送、公网打开看板 | 工作流/推送代码/文档已完成；待 GitHub 账号授权、Key 和 Webhook 才能上线 |
| 4 验收优化 | 移动端、筛选、排序、提示词和真实资讯质量调优 | 浏览器自动检查；按实际推送结果调整 | 桌面/移动端自动化检查 31 项通过；待真实数据和推送后再迭代 |

## 5. 目录结构

```
.
├─ app/                         Python 后端与流水线
│  ├─ cli.py                    命令行：run / generate / serve
│  ├─ pipeline.py               采集→去重→规则→AI→建站→推送
│  ├─ fetchers.py               CLS、第一财经、RSS、HTML 抓取
│  ├─ dedupe.py                 URL/标题/时间窗聚类
│  ├─ ai.py                     DeepSeek 调用与严格校验
│  ├─ fallback.py               规则摘要、行业/个股/方向兜底
│  ├─ digest.py                 早报/晚报窗口、排序与 Top N
│  ├─ generator.py              静态数据构建、敏感错误信息脱敏
│  ├─ wecom.py                  企业微信 Markdown 与推送
│  ├─ storage.py                SQLite 表与读写
│  ├─ api.py                    本地只读 FastAPI
│  ├─ config.py / utils.py / logging_setup.py
├─ config/                      可编辑配置
│  ├─ sources.json              信源
│  ├─ keywords.json             关键词/紧急词/全球影响词
│  ├─ industries.json           行业与细分板块
│  ├─ prompt.txt                AI 提示词
│  ├─ settings.json             排序、AI、推送、保留天数
│  └─ stock_map.json            5586 只 A 股代码校验表
├─ web/                         源：index.html / styles.css / app.js / favicon.svg
├─ site/                        构建产物：可部署的纯静态站点
├─ data/                        news.db、运行日志（日志不进 Git）
├─ tests/                       pytest 单元/集成测试（27 项）
├─ scripts/build_stock_map.py   从公开行情列表更新股票代码表
├─ .github/workflows/update-dashboard.yml
├─ docs/                        实施计划、预览截图
├─ .env.example                 本地环境变量样例（不要提交 .env）
└─ requirements.txt
```

## 6. 关键默认值与合规边界

- 时间全部以 `Asia/Shanghai` 展示；数据库存储带时区的 ISO 时间。
- 早报窗口：前一日 21:00（含）至当日 09:00（不含）；晚报：当日 09:00（含）至 21:00（不含）。
- 每条分析输出：核心事实 ≤40 字、方向、行业、板块、个股、传导逻辑（2–3 句）、强度、置信度、风险、来源、免责声明。
- 个股只接受本地代码表可验证且能通过名称消歧校验的公司：规则摘要只关联标题中明确出现的公司名或正文中带显式格式的股票代码；AI 路径与规则路径共用检测器，拒绝歧义词（如“中国银行业”里的“中国银行”）、其他公司全称中的子串（如“杭州晶华微电子”里的“华微电子”）和纯数据来源机构名。AI 给出的代码不直接采用，由本地表回填。没有就显示“未明确对应个股”。
- AI 原始输出校验失败时降级为规则摘要并标记 `rule_failed`，后续轮次不重复提交，避免反复计费。
- 公开站点只包含展示字段；信源错误信息脱敏，密钥不进仓库、不进站点、不进日志。
- 不抓登录页/付费墙；HTML 来源先检查 robots.txt；不提供买卖点、目标价或收益承诺。
