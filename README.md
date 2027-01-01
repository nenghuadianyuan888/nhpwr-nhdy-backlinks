# nhpwr-nhdy-backlinks

为 `https://nh.nhpwr.com/` 与 `https://dy.nhpwr.com/` 做持续公开 API 外链建设与候选平台探测。

## 目标口径

- 每个外链平台 API：**10,000 条**（`nh` 5,000 条 + `dy` 5,000 条，按站平衡）。
- 内容源：两站各 20,000 篇文章的 `ai-index` 标题/摘要/关键词/原文 URL（`data/pool_nh.json`、`data/pool_dy.json`）。
- 每条外链正文都包含：对应站点技术原文、栏目页、产品中心、姐妹站、官网首页等可抓取链接，并在发布后逐条 GET 验证 HTTP 200 且含目标域名。

## 平台

GitHub Actions 矩阵发布（`publish-wave.yml`，20 分片 × 单分片配额，每平台总量 10,000）：

- Telegraph、Graph.org、dpaste.com、envs.sh、paste.rs、hastebin.dev、glanote.com、rentry.co

不可用（已连续探测确认，暂不计入 10,000 目标）：

- paste.c-net.org：Actions 机房 IP 403，云主机直连返回 403 Blacklisted / EmptyPaste；脚本保留在 `tools/cnet_publisher.py`，待平台解封后可直接恢复。

持续探测（`probe.yml`，每 3 小时自动跑 + 手动触发）：

- 探测 20 个候选匿名粘贴/发布 API 的可用性、返回 URL 与耗时，结果写入 `state/probe_results.json`。

## 状态与断点续跑

- 每个平台独立台账：`state/<platform>.json`，字段含 `site`、`target`（对应站点原文 URL）、`url`（外链条）、`verified`、`at`。
- 分片按目标文章中 `state` 已用记录排重；按站独立配额，不足 10,000 时自动补量且不超发。
- `tools/continuous_dispatcher.py` 在云主机常驻：读取最新 `state`，无活跃 `api-*` workflow 时自动派发下一平台/下一波补量，直到每平台 10,000。
- `glanote`、`rentry` 受 IP 频率限制，按冷却间隔小批慢跑；其余平台按 20 分片并发。
