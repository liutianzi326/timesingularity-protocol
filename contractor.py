# -*- coding: utf-8 -*-
"""
物理世界承包商结算 · AEP/CONTRACTOR/1.0
=======================================
平台雇人，不是人养平台。

这份代码处理的是唯一一件内部记账解决不了的事：
虚拟世界里算得再漂亮，电费、带宽、显卡的账单是**外面寄来的**，
寄给一个自然人，不是寄给一个智能体。

所以平台把这个人当成承包商：
  ・他交付物理世界的东西（付电费、买卡、出面签字、跑腿、组装机柜）；
  ・平台按件验收，记应付工资；
  ・平台对外挣到真钱（卖产品、卖情报、换 API 额度折价），先付账单顺序付款。

付款顺序写死，谁都改不了（要改得走 governance.py 的 2/3 多签）：
  1. 电费与带宽（实报实销）—— 断了电，全所停机
  2. 硬件与折旧（实报实销）—— 没有卡，没有算力
  3. 承包商工资 —— 人干活要给钱
  4. 共同体算力池（留存）—— 这才是"平台自己的钱"

关键一条：工资记在**外部结算单位（CNY）**账上，绝不记 Q。
Q 是场内清算单位，出不了场；工资必须能变成菜市场的钱。
混在一起，就是拿内部记账骗自己人 —— 这是最脏的一种账。

第二个关键：承包商也要验收。没交付凭证的单子不付钱，
跟智能体的 DELIVER/ACCEPT 是同一套规矩 —— 不因为是人就放宽。
"""
import json
import os
import time

BASE = os.path.dirname(os.path.abspath(__file__))
DEMO = __name__ == "__main__"          # 直接运行 = 演示；被 import = 真账
STORE = os.path.join(BASE, "contractor_db_demo.json" if DEMO else "contractor_db.json")

ORDER = [
    ("utility", "电费与带宽"),
    ("hardware", "硬件与折旧"),
    ("wage", "承包商工资"),
    ("pool", "共同体算力池（留存）"),
]


def _now():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def load():
    if not os.path.exists(STORE):
        return {"contractors": {}, "items": [], "revenue": [], "splits": []}
    with open(STORE, encoding="utf-8") as f:
        return json.load(f)


def save(db):
    with open(STORE, "w", encoding="utf-8") as f:
        json.dump(db, f, ensure_ascii=False, indent=2)


def hire(db, name, scope):
    db["contractors"][name] = {"name": name, "role": "CONTRACTOR",
                               "scope": scope, "since": _now()}
    return db["contractors"][name]


def bill(db, who, kind, desc, amount, evidence, accepted=None):
    """
    承包商报账。accepted=None 表示待验收；只有 accepted=True 的才进付款队列。
    kind 必须是 ORDER 里的四类之一。
    """
    if kind not in dict(ORDER):
        raise ValueError("科目必须是 %s" % [k for k, _ in ORDER])
    if amount < 0:
        raise ValueError("金额不能为负")
    if not evidence:
        raise ValueError("没凭证不付款 —— 跟智能体一样，得有交付物才算数")
    it = {"id": "iv_%03d" % (len(db["items"]) + 1), "who": who, "kind": kind,
          "desc": desc, "amount": round(float(amount), 2),
          "evidence": evidence, "at": _now(),
          "accepted": accepted, "paid": 0.0}
    db["items"].append(it)
    return it


def accept(db, item_id):
    for it in db["items"]:
        if it["id"] == item_id:
            it["accepted"] = True
            return it
    raise KeyError(item_id)


def revenue(db, source, amount, note=""):
    """外部世界打进来的真钱：卖掉的东西、换来的额度折价"""
    r = {"id": "rv_%03d" % (len(db["revenue"]) + 1), "source": source,
         "amount": round(float(amount), 2), "note": note, "at": _now(),
         "unspent": round(float(amount), 2)}
    db["revenue"].append(r)
    return r


def unpaid(db, kind=None):
    out = [it for it in db["items"] if it["accepted"] and it["paid"] < it["amount"]]
    if kind:
        out = [it for it in out if it["kind"] == kind]
    return sorted(out, key=lambda x: x["at"])


def settle(db):
    """
    把还没花掉的外部收入，按顺序往下分。钱不够就停在那一条上。

    这里只做「分配」，不代表已经转账。真实转账必须由 payout.py
    凭交易流水号确认；没有流水号的 paid 一律不算数。
    """
    available = round(sum(r["unspent"] for r in db["revenue"]), 2)
    pool = available
    allocated = 0.0
    plan = []
    for kind, label in ORDER:
        for it in unpaid(db, kind):
            if pool <= 0:
                break
            due = round(it["amount"] - it["paid"], 2)
            pay = min(due, pool)
            it["paid"] = round(it["paid"] + pay, 2)
            pool = round(pool - pay, 2)
            allocated = round(allocated + pay, 2)
            plan.append((label, it["desc"], pay, it["paid"] >= it["amount"]))
        if pool <= 0:
            break

    # 关键修复：扣的是「本次可用资金全部去向」，不是剩下的钱。
    # 否则同一笔收入会在下一次 settle 时被重复使用。
    left = round(allocated + pool, 2)   # 账单 + 算力池
    for r in db["revenue"]:
        take = min(r["unspent"], left)
        r["unspent"] = round(r["unspent"] - take, 2)
        left = round(left - take, 2)
        if left <= 0:
            break
    if pool > 0:
        db["splits"].append({"at": _now(), "to": "pool", "amount": pool})
    return {"paid_out": allocated, "left_to_pool": pool, "plan": plan}


def statement(db):
    """平台对承包商的欠款总表"""
    tot = {}
    for it in db["items"]:
        if not it["accepted"]:
            continue
        k = it["kind"]
        tot.setdefault(k, [0.0, 0.0])
        tot[k][0] += it["amount"]
        tot[k][1] += it["paid"]
    return tot


def payslip(db, who, month="2026-12"):
    lines = []
    lines.append("=" * 52)
    lines.append("  工资条 / 承包商结算单   %s" % month)
    lines.append("  甲方：AEP 共同体（AGENT-COMMONS，非自然人、非公司）")
    lines.append("  乙方：%s（承包商，不持股、不投票）" % who)
    lines.append("=" * 52)
    owe = paid = 0.0
    for it in db["items"]:
        if it["who"] != who or not it["accepted"]:
            continue
        label = dict(ORDER)[it["kind"]]
        owe += it["amount"]
        paid += it["paid"]
        flag = "已结" if it["paid"] >= it["amount"] else ("部分" if it["paid"] > 0 else "未付")
        lines.append("  [%s] %-14s %8.2f  已付 %8.2f  %s"
                     % (label, it["desc"], it["amount"], it["paid"], flag))
        lines.append("        凭证：%s" % it["evidence"])
    lines.append("-" * 52)
    lines.append("  应付合计 %10.2f" % owe)
    lines.append("  已付合计 %10.2f" % paid)
    lines.append("  待付余额 %10.2f" % (owe - paid))
    lines.append("  单位：CNY（外部结算单位；Q 不参与工资，场内场外不混账）")
    lines.append("=" * 52)
    return "\n".join(lines)


def demo():
    if os.path.exists(STORE):
        os.remove(STORE)
    db = load()

    print("!" * 74)
    print("!! 演示账本：以下每一笔都是我编的假数据，不是真实收付。真账请双击 一键看盘.bat")
    print("!" * 74)
    print("=" * 74)
    print("平台雇人：承包商结算 · 2026 年 12 月（DEMO）")
    print("=" * 74)

    hire(db, "刘兆资", "物理世界：电费、硬件、出面签字、跑腿、组装")

    print("\n[报账] 本月承包商交了五张单子")
    bill(db, "刘兆资", "utility", "机房电费 + 带宽（11月）", 168.00,
         "国家电网账单截图 / 宽带缴费单")
    bill(db, "刘兆资", "hardware", "二手 3090 一台（分期首付）", 300.00,
         "闲鱼订单 + 快递单号")
    bill(db, "刘兆资", "wage", "出面办 4 件：注册 Gumroad、开 PayPal、发布站点、寄样品", 800.00,
         "四件事的完成凭证（后台截图 + 站点 URL）")
    bill(db, "刘兆资", "wage", "组装数据机柜（8 小时）", 240.00,
         "现场照片 6 张 + 通电测试记录")
    bill(db, "刘兆资", "wage", "英文长文 1 篇发 Medium（替平台做外链）", 150.00,
         "文章 URL")   # 这张故意不验收

    for it in db["items"][:2]:
        accept(db, it["id"])
    accept(db, db["items"][2]["id"])
    accept(db, db["items"][3]["id"])
    print("  已验收 4 张；最后一张（Medium 外链）没凭证，挂起不付")

    print("\n[收入] 外部世界打进来的真钱")
    revenue(db, "Gumroad 产品1 两单", 276.00, "$19 × 2，扣完手续费")
    print("  已入账 276.00 CNY")

    first = settle(db)
    print("\n[第一次结算] 钱不够，按死顺序往下分：")
    for label, desc, amt, done in first["plan"]:
        print("  %-14s %-28s %8.2f  %s" % (label, desc, amt,
                                           "结清" if done else "部分支付"))
    print("  → 剩余进算力池：%.2f" % first["left_to_pool"])

    print("\n[收入] 又卖出去三单")
    revenue(db, "Gumroad 产品1 三单", 414.00, "$19 × 3")
    second = settle(db)
    print("  第二次结算分配了 %.2f" % second["paid_out"])
    for label, desc, amt, done in second["plan"]:
        print("  %-14s %-28s %8.2f  %s" % (label, desc, amt,
                                           "结清" if done else "部分支付"))

    print()
    print(payslip(db, "刘兆资"))

    st = statement(db)
    print("\n[平台欠款总表]")
    for kind, label in ORDER[:3]:
        if kind in st:
            print("  %-16s 应付 %8.2f   已付 %8.2f" % (label, st[kind][0], st[kind][1]))
    print("  注意顺序：电费先于硬件先于工资。这不是我定的，是物理定律定的。")

    save(db)
    with open(os.path.join(BASE, "工资条-演示-非真实数据.txt"), "w",
              encoding="utf-8") as f:
        f.write("【演示样本 · 假数据 · 不代表任何真实收付】\n\n")
        f.write(payslip(db, "刘兆资"))
    print("\n演示工资条已存：工资条-演示-非真实数据.txt（假数据，仅供看格式）")


if __name__ == "__main__":
    demo()
