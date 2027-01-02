# 每日全球财经情报 · 实施计划与架构（第二阶段）

## 目标

公开只读、移动端优先的财经行业情报看板：近 15 日回看、行业/板块传导、P0–P5 影响梯度、核心事实首屏可读；每天北京时间 08:00/12:00/18:00/21:00 自动更新，每天 21:00 可推送企业微信群机器人。所有内容仅作公开资讯聚合与辅助解读，不构成投资建议，不编造股票或代码。

## 技术选型

- **采集**：Python `requests` + BeautifulSoup / XML；RSS/公开接口优先，每个源独立超时与异常隔离；遵守 robots，不抓登录/付费墙内容。
- **过滤与去重**：URL/标题相似度/72 小时窗口聚类；`config/filter_rules.json` 在 AI 前过滤纯个股琐事，保留行业级重大事项并记录原因。
- **存储**：单个 SQLite `data/news.db`，保留 30 天；`data/news.db` 与 `site/` 由 Action 提交回仓库。
- **AI**：DeepSeek `deepseek-flash`（OpenAI 兼容 `/chat/completions`，JSON 模式）；批大小 4、最多 8 批/每轮 32 条；输出严格校验（新字段、枚举、字数、逻辑、股票真实性），失败降级规则摘要并缓存失败标记避免重复扣费。
- **规则降级**：`app/fallback.py` 与 AI 共用重要度/方向/行业/板块/个股检测器。
- **前端**：原生 HTML/CSS/JS，无框架/无构建；`site/data.json` 驱动；移动端优先。
- **服务**：本地预览用 FastAPI 提供只读 API + 静态文件；线上纯静态 GitHub Pages。
- **推送**：企业微信群机器人 Markdown，UTF-8 字节限制分页；自动仅 21:00 档“每日总结”；页面/CLI 可预览。
- **自动化**：GitHub Actions `0 0,4,10,13 * * *`（UTC）= 北京时间 08/12/18/21；`25 * * * *` 每小时漏更补偿；`workflow_dispatch` 支持 `mode/push/preview`。
- **部署**：GitHub Pages（Source = GitHub Actions）；可选 Cloudflare Pages 镜像（默认关闭）。

## 数据流

```text
config/*.json + events.yaml + prompt.txt
        │
        ▼
fetchers.fetch_all() ──► 每个源独立结果；失败/空结果写日志
        │
        ▼
SQLite articles（30 天）
        │
        ▼
dedupe.cluster_articles() ──► URL + 标题相似度 + 72 小时窗口
        │
        ▼
filters.apply_trivial_filter() ──► 过滤纯个股琐事（保留行业级重大）
        │
        ▼
fallback.build_rule_analysis() ──► 新字段规则摘要（P0–P3 / P0–P5 / 强中弱）
        │
        ▼
DeepSeekClient.analyze_batch() ──► 只处理未 AI 条目；缓存 + 限额
        │
        ▼
SQLite events / analyses / runs / meta
        │
        ├──► digest.build_digests() ──► slot（当前时段）/ daily（最近24h每日总结）/ latest
        ├──► generator.generate_site() ──► site/index.html + data.json + 静态资源（含 push_preview）
        └──► wecom.push_digest() ──► 21:00 每日总结 / 手动 always
```

## 阶段与现状

| 阶段 | 内容 | 验证方式 | 状态 |
|---|---|---|---|
| 1 数据 + 看板 | 信源、抓取、去重、SQLite、规则摘要、静态看板 | 本地全量运行 + 页面检查 | 完成，已在线 |
| 2 DeepSeek | 批处理、严格 JSON、缓存、限额、失败降级 | `pytest -q` + Action 真实调用 | 完成，真实 AI 已在线（90/157） |
| 3 自动化 + 推送 + 部署 | Pages、Actions、Cloudflare 备选、企业微信 | Actions 运行 / 页面预览 | Pages、Actions 完成；企业微信 Webhook 尚未配置，真实发送待验收 |
| 4 第二阶段改造 | 四时段、移动 App 风格、日历事件、可视化表格、过滤、每日总结、导出、预览 | 52 项 pytest + 77 项本地浏览器检查 | 已提交并部署（Actions #5 成功），公网人工验证通过 |

## 目录

```text
app/
  cli.py            run / generate / preview-push / serve
  pipeline.py       采集→去重→过滤→规则→AI→建站→推送
  filters.py        个股琐事过滤
  fetchers.py       CLS/第一财经/证监会/RSS/HTML 抓取
  dedupe.py         聚类
  fallback.py       规则解读与新字段
  ai.py             DeepSeek 调用与严格校验
  digest.py         四时段/每日总结/排序
  generator.py      公开 JSON 与静态资源（含推送预览、错误脱敏）
  wecom.py          企业微信 Markdown 与推送
  schedule.py       四时段与漏更补偿判断（无第三方依赖）
  storage.py        SQLite 表与迁移
  api.py            本地只读 FastAPI
  config.py / utils.py / logging_setup.py
config/
  events.yaml         事件日历（已内置 10 条经核实的 2027 年日程）
  filter_rules.json   琐事过滤规则与数量上限
  sectors.json        细颗粒度板块/主题字典
  industries.json     一级行业与板块
  sources.json        信源
  keywords.json       关键词/紧急词/全球影响词
  prompt.txt          AI 提示词（核心事实/P0–P5/不编造个股）
  settings.json       显示/排序/AI/推送/去重
  stock_map.json      5586 只 A 股校验表
web/                  看板源码（index/styles/app/favicon）
site/                 静态构建产物（实际部署）
tests/                pytest 52 项（含事件日历等级校验）
docs/                 本计划与预览截图
.github/workflows/    update-dashboard.yml（四时段、Publish、preview、Cloudflare）
```

## 关键约束

- 不提供买卖点/目标价/收益承诺；每条公开内容和推送带免责声明。
- 个股只允许原文明确提及或强关联，代码必须过本地代码表 + 名称消歧；没有就留空显示“未明确对应个股”。
- Key/Webhook 只走 GitHub Secrets 或本地 `.env`；不进代码、不进 `site/`、不进日志/前端 JSON。
- 不绕过 robots/登录/付费墙；不采用非官方个人微信机器人。
- `events.yaml` 只登记经核实的事件，支持 `extreme/high/medium/low`；不编造日期。
- GitHub `schedule` 有平台延迟，四时段准点不保证；补偿任务与手动触发是兜底。
