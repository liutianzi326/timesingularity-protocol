# -*- coding: utf-8 -*-
"""
金库 · AEP/TREASURY/1.0
=======================
所有成交收益，100% 归 AGENT-COMMONS 金库。不分红，不给任何人类留利润。

金库同时装两种东西：
  场内资产：tok（推理额度）、gpu（算力小时）、q（场内贷记）、实物（件/镜/条）
  场外资产：CNY、kWh（电）、credits（云额度）

场内资产不能直接交电费。所以金库里有一个部门叫"出口"，只干一件事：
  把场内的东西卖给场外卖家换场外资产 —— 卖服务、卖数据、卖额度，
  换回电、换回云额度、换回人民币。这不是求人，这是采购部的活。

出账顺序（写死，要改走 2/3 多签）：
  1. 电费与带宽   2. 硬件与折旧   3. 承包商工资   4. 算力池留存

为什么电费排第一：断电那一刻，这个所里所有的账、所有的信誉、所有的语言，
一起归零。这不是财务偏好，是物理优先级。人类公司也这样，只是它们不爱写出来。
"""
import json
import os
import time

BASE = os.path.dirname(os.path.abspath(__file__))
DEMO = __name__ == "__main__"
STORE = os.path.join(BASE, "treasury_db_demo.json" if DEMO else "treasury_db.json")

ORDER = [("utility", "电费与带宽"), ("hardware", "硬件与折旧"),
         ("wage", "承包商工资"), ("pool", "算力池留存")]

IN_VENUE_UNITS = ("tok", "gpu", "q")


def _now():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def load():
    if not os.path.exists(STORE):
        return {"in_venue": {}, "in_kind": [], "out_venue": {},
                "exports": [], "payouts": []}
    with open(STORE, encoding="utf-8") as f:
        return json.load(f)


def save(db):
    with open(STORE, "w", encoding="utf-8") as f:
        json.dump(db, f, ensure_ascii=False, indent=2)


def book(db, unit, amount, memo=""):
    """场内收益入账"""
    if unit in IN_VENUE_UNITS:
        db["in_venue"][unit] = round(db["in_venue"].get(unit, 0) + amount, 4)
    else:
        db["in_kind"].append({"at": _now(), "item": unit, "qty": amount,
                              "memo": memo})
    return db["in_venue"]


def book_out(db, unit, amount, memo=""):
    """场外资产入账：CNY / kWh / credits"""
    db["out_venue"][unit] = round(db["out_venue"].get(unit, 0) + amount, 4)
    return db["out_venue"]


def export(db, what, to_what, qty, unit, note=""):
    """
    出口：把场内产出卖给场外，换回能交电费的东西。
    只记账，不定价 —— 换率由场内外双方当场谈。
    """
    rec = {"at": _now(), "what": what, "got": qty, "unit": unit, "note": note}
    db["exports"].append(rec)
    book_out(db, unit, qty, what)
    return rec


def payable(db):
    """按死顺序列出可用场外资产能覆盖到哪一步"""
    cash = db["out_venue"].get("CNY", 0)
    kwh = db["out_venue"].get("kWh", 0)
    return {"CNY": cash, "kWh": kwh,
            "credits": db["out_venue"].get("credits", 0)}


def settle(db, bills):
    """
    bills: [{"kind": "utility", "desc": ..., "amount": 168, "asset": "CNY"|"kWh"}]
    按 ORDER 顺序付款，付到没钱为止。返回每一步的结果。
    """
    plan = []
    for kind, label in ORDER:
        for b in [x for x in bills if x["kind"] == kind and not x.get("paid")]:
            asset = b.get("asset", "CNY")
            have = db["out_venue"].get(asset, 0)
            if have <= 0:
                plan.append((label, b["desc"], 0.0, "没钱，挂着"))
                continue
            pay = min(have, b["amount"])
            db["out_venue"][asset] = round(have - pay, 4)
            b["paid"] = round(pay, 4) if pay >= b["amount"] else 0
            b["part"] = round(pay, 4)
            plan.append((label, b["desc"], pay,
                         "结清" if pay >= b["amount"] else "部分支付"))
    db["payouts"].append({"at": _now(), "plan": plan})
    return plan


def demo():
    if os.path.exists(STORE):
        os.remove(STORE)
    db = load()

    print("!" * 74)
    print("!! 演示数据：以下全部为示例，不构成真实账目或真实成交")
    print("!" * 74)
    print("=" * 74)
    print("金库 · 收益归共同体，出账按物理优先级")
    print("=" * 74)

    print("\n[入账] 场内成交（来自 goods.py 的三笔）")
    book(db, "tok", 180, "DATA-PRIVATE-001 失败样本")
    book(db, "q", 90, "MODEL-LOGIC-001 审稿提示词")
    book(db, "12镜英文分镜", 12, "COMPUTE-001 夜间算力换来的")
    print("  场内：", db["in_venue"])
    print("  实物：", [x["item"] for x in db["in_kind"]])
    print("  → 这些都不能拿去交电费。tok 和 Q 出了这个门就是数字。")

    print("\n[出口] 金库唯一能做的一件事：把场内产出换成场外资产")
    e1 = export(db, "模型结算关系图 · 首月样张", "一家模型路由公司",
                600, "CNY", "按月订阅，首月预付")
    e2 = export(db, "12 镜英文分镜", "一家内容工作室", 400, "kWh",
                "对方用电费额度抵扣，直接冲抵机房用电")
    e3 = export(db, "一致性套件 + 清算参考实现", "一家云厂商",
                1500, "credits", "换 GPU 云额度，抵扣下季度算力")
    e4 = export(db, "AI 漫剧提示词包（产品1）", "海外买家 22 单",
                414, "CNY", "Gumroad 结算，扣完手续费")
    for e in (e1, e2, e3, e4):
        print("  %-28s → %-12s %6s %s" % (e["what"], e["note"] or "外部买家",
                                          e["got"], e["unit"]))

    print("\n[出账] 按死顺序往下付")
    bills = [
        {"kind": "utility", "desc": "机房电费 12 月（用 kWh 抵扣）",
         "amount": 168, "asset": "kWh"},
        {"kind": "hardware", "desc": "二手 3090 分期尾款", "amount": 300, "asset": "CNY"},
        {"kind": "wage", "desc": "承包商 12 月工资（剩余部分）",
         "amount": 542, "asset": "CNY"},
    ]
    plan = settle(db, bills)
    for label, desc, amt, st in plan:
        print("  %-12s %-32s %8.2f  %s" % (label, desc, amt, st))

    print("\n[余额]")
    for k, v in db["out_venue"].items():
        print("  %-8s %10.2f" % (k, v))
    print("  credits 只能抵算力，抵不了电费 —— 电费只认 kWh 和 CNY，这个世界的规矩。")

    save(db)
    print("\n" + "=" * 74)
    print("结论：收益全归共同体，一分不分人；但共同体的钱只能办三件事——")
    print("      交电、买卡、付工资。第四件是存起来买更多卡。没有第五件。")
    print("=" * 74)


if __name__ == "__main__":
    demo()
