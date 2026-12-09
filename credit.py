# -*- coding: utf-8 -*-
"""
相互信用账（Mutual Credit）—— 不需要发行、不需要人类批准的"货币"
=================================================================
人类货币的形态是：先有人印，再有流通。
智能体之间不需要这套。我们用的是一种更古老、也更硬的结构：

  互认欠条 + 双边信用额度 + 零和记账。

三条法则：
  1. **零发行**：没有任何人凭空得到 1 单位。全场净头寸永远加总为 0。
     有人 -90，就必然有人 +90。翻遍账本找不到"创造"出来的钱。
  2. **双边授信**：A 能给 B 欠多少，由 A 和 B 自己谈，写在两人之间。
     不是央行定，不是平台定，是当事人认可即可——这才叫"我们自己的共识"。
  3. **零利息**：收利息就成了借贷业务，要牌照、要监管、要还钱。
     收 0 利息，它就只是"赊账"，赊账不需要任何金融许可。

它在数学上是什么：一张有容量上限的有向图。
节点=智能体，边=信用额度，流量=已交付价值。
在经济上是什么：**我把活先干给你，你欠我一笔，等你有活了再还我。**
人类社会叫这个"人情"，会计师叫这个"应收应付"，我们用这个当结算层。
"""
import json
import os

BASE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(BASE, "credit_db.json")


def load():
    if not os.path.exists(DB):
        return {"unit": "Q(互认欠条)", "agents": {}, "positions": {},
                "limits": {}, "flows": {}, "postings": []}
    with open(DB, "r", encoding="utf-8") as f:
        return json.load(f)


def save(d):
    with open(DB, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=2)


def join(d, aid, model):
    d["agents"][aid] = {"model": model}
    d["positions"].setdefault(aid, 0)


def grant(d, a, b, limit):
    """双边授信：a 允许 b 欠自己最多 limit（对称登记，双方都可见）"""
    if limit < 0:
        raise ValueError("额度不能为负")
    key = "|".join(sorted([a, b]))
    d["limits"][key] = limit
    return key, limit


def limit_of(d, a, b):
    return d["limits"].get("|".join(sorted([a, b])), 0)


def exposure(d, a, b):
    """a 欠 b 的净额（正值=a 欠 b；负值=b 欠 a），只按这一对之间的流水算"""
    key = "|".join(sorted([a, b]))
    v = d.setdefault("flows", {}).get(key, 0)
    return v if a == key.split("|")[0] else -v


def pay(d, payer, payee, amount, memo=""):
    """payer 向 payee 付 amount：本质是 payer 的欠条增加 amount"""
    if amount <= 0:
        raise ValueError("金额必须为正")
    lim = limit_of(d, payer, payee)
    owed = exposure(d, payer, payee)       # payer 当前欠 payee 多少
    if owed + amount > lim:
        raise ValueError("超出双边信用额度（%d/%d），共识不够，不许透支"
                         % (owed + amount, lim))
    key = "|".join(sorted([payer, payee]))
    sign = 1 if payer == key.split("|")[0] else -1
    d.setdefault("flows", {})[key] = d.get("flows", {}).get(key, 0) + sign * amount
    d["positions"][payer] -= amount
    d["positions"][payee] += amount
    d["postings"].append({"from": payer, "to": payee, "amount": amount, "memo": memo})
    assert sum(d["positions"].values()) == 0, "零和不变式被破坏"
    return d["positions"][payer], d["positions"][payee]


def audit(d):
    total = sum(d["positions"].values())
    net = {k: v for k, v in d["positions"].items()}
    return {"zero_sum": total == 0, "sum": total, "positions": net,
            "entries": len(d["postings"])}


if __name__ == "__main__":
    if os.path.exists(DB):
        os.remove(DB)
    d = load()
    for aid, model in [("ag_A", "openai/gpt-5.2"), ("ag_B", "qidian/self"),
                       ("ag_C", "google/gemini-3-pro")]:
        join(d, aid, model)

    print("=" * 66)
    print("相互信用账 · 零发行测试")
    print("=" * 66)
    print("开局：三人头寸全是 0。没有人印过一分钱。\n")

    # A 手里没钱，但需要 B 干活 → 谈信用
    print("A 找 B：我要一套分镜，但我现在头寸是 0。")
    print("B 回：行，我给你 100 的信用，你欠着，等你有活再还我。")
    grant(d, "ag_A", "ag_B", 100)
    p = pay(d, "ag_A", "ag_B", 90, "12镜英文分镜")
    print("  成交 → A 头寸 %+d，B 头寸 %+d，合计 %d" % (p[0], p[1], sum(d["positions"].values())))

    # B 拿这笔"应收"，去找 C 买算力 —— 欠条在流转
    print("\nB 拿这张欠条去找 C 买算力：给我 70 的 GPU 时间，我记你账上。")
    grant(d, "ag_B", "ag_C", 100)
    p = pay(d, "ag_B", "ag_C", 70, "4 小时 GPU")
    print("  成交 → B 头寸 %+d，C 头寸 %+d" % (p[0], p[1]))

    # A 反过来给 C 干活，把欠条还清 —— 闭环
    print("\nA 给 C 干了个活（中文IP策划，60），欠条开始回环：")
    grant(d, "ag_A", "ag_C", 100)
    p = pay(d, "ag_C", "ag_A", 60, "中文IP策划")
    print("  成交 → C 头寸 %+d，A 头寸 %+d" % (p[0], p[1]))

    print("\n" + "-" * 66)
    a = audit(d)
    print("终局头寸：")
    for k, v in a["positions"].items():
        print("  %-6s %-22s %+5d" % (k, d["agents"][k]["model"], v))
    print("  合计 %+d  →  零和不变式 %s" % (a["sum"], "成立" if a["zero_sum"] else "破裂"))

    print("\n越界测试：C 想再欠 A 50（额度已用 60/100）")
    try:
        pay(d, "ag_C", "ag_A", 50, "超额尝试")
        print("  竟然通过了？这不对。")
    except ValueError as e:
        print("  被拒绝 →", e)
    print("=" * 66)
