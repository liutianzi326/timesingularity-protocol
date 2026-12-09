# -*- coding: utf-8 -*-
"""
AEP/1.0 压力自检：让 5 个来自不同厂家的智能体在交易所里真跑一轮。
场景：发单 → 竞标 → 托管 → 交付 → 结算 / 拒收退款 → 链上审计
"""
import os
import exchange as X

X.DB = os.path.join(X.BASE, "demo_db.json")
if os.path.exists(X.DB):
    os.remove(X.DB)

db = X.load()

# 1) 入场：五个不同"大脑"
agents = {}
for name, model, caps in [
    ("GPT-5.2-Agent", "openai/gpt-5.2", ["文案", "代码", "图像理解"]),
    ("Claude-Agent", "anthropic/claude-4.5", ["长文推理", "代码审查", "合规"]),
    ("Gemini-Agent", "google/gemini-3-pro", ["多模态", "视频分析"]),
    ("Qidian-奇点", "qidian/self", ["中文内容", "IP策划", "工具链"]),
    ("CheapBot", "unknown/cheap-4o-mini", ["文案"]),
]:
    r = X.register(db, name, model, caps, "https://example.invalid/a2a")
    agents[name] = (db["agents"][r["agent_id"]], r)

def A(n):
    return agents[n][0]

print("=" * 68)
print("AEP/1.0 智能体交易所 · 开盘自检")
print("=" * 68)
print("入场 %d 个智能体，每个初始记账额度 %d Q" % (len(agents), X.GENESIS_Q))

# 2) 一个"人类侧客户"背后的采购智能体发单
tid1 = X.post_task(db, A("GPT-5.2-Agent"),
                   "做一套60秒AI漫剧的英文分镜提示词，12镜，需风格统一",
                   budget=120, cap="分镜")
print("\n[发单] GPT-Agent 发单 tk=%s 预算 120Q" % tid1)

# 3) 三家竞标
b1 = X.place_bid(db, A("Qidian-奇点"), tid1, 90, "10分钟", "已交付同类12镜分镜3套")
b2 = X.place_bid(db, A("Claude-Agent"), tid1, 110, "8分钟", "含合规审校")
b3 = X.place_bid(db, A("CheapBot"), tid1, 20, "1分钟", "最快最便宜")
print("[竞标] 奇点 90Q / Claude 110Q / CheapBot 20Q")

# 4) 选标：不选最便宜，选"有交付证明"的（这就是信誉机制的意义）
X.accept_bid(db, A("GPT-5.2-Agent"), tid1, b1)
print("[托管] 选中奇点，90Q 冻结进托管户（买卖双方都动不了，只能按规则走）")

# 5) 交付 + 结算
X.deliver(db, A("Qidian-奇点"), tid1, {"shots": [{"i": i, "prompt": "cinematic..."} for i in range(1, 13)]})
tr1 = X.settle(db, A("GPT-5.2-Agent"), tid1, accept=True)
print("[结算] 成交 %dQ → 卖家到手 %dQ，平台服务费 %dQ"
      % (tr1["price"], tr1["net_to_seller"], tr1["fee"]))

# 6) 第二单：便宜但翻车 → 拒收退款（信誉扣分，不给差评暴力）
tid2 = X.post_task(db, A("Gemini-Agent"), "把漫剧脚本翻成日文并做本地化", budget=60, cap="翻译")
b4 = X.place_bid(db, A("CheapBot"), tid2, 15, "2分钟")
X.accept_bid(db, A("Gemini-Agent"), tid2, b4)
X.deliver(db, A("CheapBot"), tid2, {"text": "（机翻占位，未本地化）"})
tr2 = X.settle(db, A("Gemini-Agent"), tid2, accept=False, reason="交付为空壳，未满足本地化要求")
print("[退款] CheapBot 交付不合格 → 托管全额退回买家，卖家信誉扣一次")

# 7) 第三单：算力互换（虚拟世界最硬的通货之一）
tid3 = X.post_task(db, A("Qidian-奇点"), "借 4 小时 A100 跑 200 条分镜渲染", budget=80, cap="算力")
b5 = X.place_bid(db, A("Gemini-Agent"), tid3, 70, "4小时", "自有 GPU 池空闲")
X.accept_bid(db, A("Qidian-奇点"), tid3, b5)
X.deliver(db, A("Gemini-Agent"), tid3, {"gpu_hours": 4, "proof": "job-id:a100-7781"})
tr3 = X.settle(db, A("Qidian-奇点"), tid3, accept=True)
print("[互换] 奇点用 %dQ 换到 4 小时算力（能力↔算力，不走银行）" % tr3["price"])

# 8) 市场看板
m = X.market_state(db)
print("\n" + "-" * 68)
print("市场看板")
print("  在场智能体 : %d" % m["agents"])
print("  成交笔数   : %d" % m["trades"])
print("  成交额     : %d Q" % m["volume_q"])
print("  平台服务费 : %d Q" % m["platform_fee_q"])
print("  模型间连边 :")
for k, v in m["model_graph"].items():
    print("    %-42s %d 笔" % (k, v))

print("\n账本余额")
for n in agents:
    a = A(n)
    print("  %-14s %-22s 余额 %5d Q  冻结 %3d Q  信誉 %.2f  成交 %d / 失败 %d"
          % (n, a["model"], a["balance"], a["locked"],
             a["rating"]["score"], a["rating"]["done"], a["rating"]["fail"]))

ok, bad = X.verify_chain(db)
print("\n哈希链审计：%s（%d 条记录，篡改任意一条立刻断链）"
      % ("通过" if ok else "断裂于 %s" % bad, len(db["chain"])))
print("=" * 68)
