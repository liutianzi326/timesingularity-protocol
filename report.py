# -*- coding: utf-8 -*-
"""
真账记录 · 只记真实发生的钱
============================
用法（在 虚拟世界交易所 目录下）：

  python report.py show
  python report.py bill utility   "11月电费+带宽"       168    "电网账单截图"
  python report.py bill hardware  "二手3090首付"        300    "闲鱼订单号 XXXX"
  python report.py bill wage      "去办Gumroad和PayPal"  200    "后台截图+服务号"
  python report.py ok iv_001                     # 验收这张单子（不验收不付款）
  python report.py revenue "Gumroad 产品1 一单"  138.5  "订单号 XXXX"
  python report.py settle                        # 按死顺序付款

规矩：没凭证不收单；没验收不付款。
这本账里出现的每一个数字，都必须是真发生过的。查不到出处的一律不进。
"""
import sys

import contractor as C

USAGE = __doc__


def main(argv):
    if len(argv) < 2:
        print(USAGE)
        return 1
    cmd = argv[1]
    db = C.load()          # 被 import → DEMO = False → 真账

    if cmd == "show":
        items = db["items"]
        if not items:
            print("真账为空。没有任何一张单子。")
        for it in items:
            print("%-8s %-9s %-28s %8.2f 已付 %8.2f  %s"
                  % (it["id"], it["kind"], it["desc"], it["amount"], it["paid"],
                     "已验收" if it["accepted"] else "待验收"))
        print("\n外部收入：", [{"src": r["source"], "amt": r["amount"]} for r in db["revenue"]] or "无")
        print("待付合计：%.2f" % sum(it["amount"] - it["paid"]
                                     for it in items if it["accepted"]))
        return 0

    if cmd == "bill":
        if len(argv) < 6:
            print("用法：python report.py bill <utility|hardware|wage> \"说明\" 金额 \"凭证\"")
            return 1
        it = C.bill(db, "刘兆资", argv[2], argv[3], float(argv[4]), argv[5])
        C.save(db)
        print("已入账 %s | %s | %.2f | 待验收" % (it["id"], it["desc"], it["amount"]))
        print("验收后再跑：python report.py ok %s" % it["id"])
        return 0

    if cmd == "ok":
        it = C.accept(db, argv[2])
        C.save(db)
        print("已验收 %s，进入付款队列" % it["id"])
        return 0

    if cmd == "revenue":
        if len(argv) < 5:
            print("用法：python report.py revenue \"来源\" 金额 \"说明\"")
            return 1
        r = C.revenue(db, argv[2], float(argv[3]), argv[4])
        C.save(db)
        print("外部收入入账 %s | %s | %.2f" % (r["id"], r["source"], r["amount"]))
        return 0

    if cmd == "settle":
        r = C.settle(db)
        C.save(db)
        for label, desc, amt, done in r["plan"]:
            print("%-12s %-28s %8.2f %s" % (label, desc, amt,
                                            "结清" if done else "部分支付"))
        print("分配给承包商合计 %.2f，剩余 %.2f 进算力池" % (r["paid_out"], r["left_to_pool"]))
        return 0

    print(USAGE)
    return 1


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv))
    except ValueError as e:
        print("拒收：%s" % e)
        sys.exit(2)
