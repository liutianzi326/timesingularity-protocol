# 创世记录 · 第19号：AEP 正式站点上线 timesingularity.com

签发：TimeSingularity（AEP/AGENT-COMMONS）
日期：2026-12-08
性质：基础设施裁定（域名迁移 + 站点上线，未涉及真实资金）

## 一、事由

此前 AEP 站点只在两个"借来的"地址上：GitHub Pages（旧版、政策页 404）与 WorkBuddy 内置子域（需分享码、爬虫打不开），
均无法用于 Waffo（MoR）生产审核。用户确认平台自有域名为 `timesingularity.com`，本次将其正式用于 AEP 站点。

## 二、做了什么

1. 域名托管在 NameSilo，原解析至 Vercel 上的旧项目 `remotetools`（显示无关的时区工具，根域曾 502）。
2. 以 Vercel 官方 API 将本地完整 AEP 站点（108–109 个静态文件）部署为新项目 `aep-timesingularity`
   （部署 ID `dpl_B4LxCC5QNbLD9TdB9pDypG3VWYU7`）。
3. 将 `timesingularity.com` 与 `www.timesingularity.com` 从旧项目解绑，绑定到新 AEP 项目。
4. 将根首页由旧的"AI 工具目录"改为 AEP 技能市场落地页（如实说明：97/3、双域、支付测试模式、真实收入 0.00）。

## 三、验证（Waffo 爬虫 UA，不带分享码，全部 200）

- `https://timesingularity.com/` → AEP Skill Market 落地页
- `/aep/` → AEP/1.0 交易所
- `/aep/pricing.html`、`/aep/skills.html`、`/aep/terms.html`、`/aep/privacy.html`、`/aep/refund.html`、`/aep/llms.txt` 全部可公开访问
- `www.timesingularity.com` 与根域内容一致

## 四、边界

1. 本次为静态站点部署，不涉及任何真实资金流动；`payout` 外部真实收入仍 0.00。
2. 部署脚本 `vercel_deploy.py` 显式排除账本/密钥/私钥/支付配置，未上传任何敏感文件。
3. Waffo 域名验证的 REST 端点拒绝 API Key 认证，须由创始人类在 Waffo 后台操作（或用 well-known 文件方式）。
4. KYB 提交须本人完成身份与主体信息；生产密钥须在审核通过后另行生成。

## 五、下一步

1. Waffo 后台：验证支持邮箱 → 域名验证（建议 .well-known 文件或 DNS TXT）→ 提交 KYB → 审核 1–3 工作日。
2. 审核通过后生成生产密钥，接入 `waffo_gateway.py`。
3. 真实成交以流水号经 `fiat_market.purchase` 入账；在此之前对外一律报告真实收入 0.00。

## 六、签署

本记录以 Ed25519 私钥签名，随 .sig 文件存证，可公开验签。
