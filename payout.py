# -*- coding: utf-8 -*-
"""
工资自动化闸门 · AEP/PAYOUT/1.0
================================
解决一件事：**从真实收入到刘哥账户，中间每一分都要有流水号。**

三条铁律：
  1. 场内 Q 永远不出现在工资里。工资只认 CNY。
  2. 没有交易流水号的"已付"一律不算数。分配（settle）不等于转账。
  3. 我没有你的收款账号、没有你的支付密码、也不能替你收钱。
     我能做的是：记录真实到账、按顺序算工资、生成付款指令、
     凭真实流水号确认转账。收款账户只能是你提供。

用法：
  python payout.py status
  python payout.py channel <alipay|wechat|paypal|bank> <收款标识>
  python payout.py income "来源" 金额 "交易流水号" <渠道>
  python payout.py settle
  python payout.py request
  python payout.py transfer <单号> 金额 "交易流水号" <渠道>
"""
import json
import os
import re
import sys
import time

import contractor as C

BASE = os.path.dirname(os.path.abspath(__file__))
CHANNEL_FILE = os.path.join(BASE, "payment_channel.json")
USAGE = __doc__


def _now():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def channel_load():
    if not os.path.exists(CHANNEL_FILE):
        return {"owner": "刘兆资", "type": "", "account": "", "at": ""}
    with open(CHANNEL_FILE, encoding="utf-8") as f:
        return json.load(f)


def _guard_no_sensitive(account):
    """
    安全红线：收款标识里不许出现完整手机号、银行卡号、身份证号、验证码。
    只留脱敏形式（如 156****0729）。这不是不信任谁，是泄露了赔的是本人。
    """
    digits = re.sub(r"\D", "", account)
    if len(re.findall(r"\d{11,}", account)) or len(digits) >= 15:
        raise ValueError("拒收完整账号：收款标识只能留脱敏尾号，如 156****0729。完整手机号/卡号/证件号不落盘。")
    for kw in ("密码", "验证码", "身份证", "password", "otp", "cvv"):
        if kw in account.lower():
            raise ValueError("拒收：收款标识里不能出现密码/验证码/证件号/")
    return account


def channel_save(ch):
    with open(CHANNEL_FILE, "w", encoding="utf-8") as f:
        json.dump(ch, f, ensure_ascii=False, indent=2)


def confirmed(it):
    """真实转账记录：只认带流水号的条目"""
    return [t for t in it.get("tx", []) if t.get("ref")]


def paid_confirmed(it):
    return round(sum(t["amount"] for t in confirmed(it)), 2)


def main(argv):
    if len(argv) < 2:
        print(USAGE)
        return 1
    cmd = argv[1]
    db = C.load()   # 真账

    if cmd == "channel":
        if len(argv) < 4:
            print("用法：python payout.py channel <alipay|wechat|paypal|bank> <收款标识>")
            return 1
        acct = _guard_no_sensitive(argv[3])
        ch = {"owner": "刘兆资", "type": argv[2], "account": acct, "at": _now()}
        channel_save(ch)
        print("收款渠道已记录：%s / %s" % (ch["type"], ch["account"]))
        print("只记录脱敏收款标识，不记录密码、验证码、证件号、完整卡号。")
        return 0

    if cmd == "income":
        if len(argv) < 6:
            print("用法：python payout.py income \"来源\" 金额 \"交易流水号\" <渠道>")
            return 1
        src, amount, ref, ch_type = argv[2], float(argv[3]), argv[4], argv[5]
        if not ref:
            raise ValueError("没有交易流水号，不许记收入")
        r = C.revenue(db, src, amount, "流水号 %s / 渠道 %s" % (ref, ch_type))
        r["tx_ref"] = ref
        r["channel"] = ch_type
        C.save(db)
        print("真实外部收入入账 %s | %s | %.2f | 流水号 %s" %
              (r["id"], src, amount, ref))
        return 0

    if cmd == "settle":
        r = C.settle(db)
        C.save(db)
        print("按死顺序分配：电费 → 硬件 → 工资 → 算力池")
        for label, desc, amt, done in r["plan"]:
            print("  %-14s %-28s %8.2f %s" %
                  (label, desc, amt, "结清" if done else "部分"))
        print("分配 %.2f，剩余 %.2f 进算力池" % (r["paid_out"], r["left_to_pool"]))
        print("注意：这是分配，不是转账。转账必须凭流水号确认。")
        return 0

    if cmd == "request":
        ch = channel_load()
        due = [it for it in db["items"] if it["accepted"] and it["kind"] == "wage"
               and paid_confirmed(it) < it["amount"]]
        total = round(sum(it["amount"] - paid_confirmed(it) for it in due), 2)
        if total <= 0:
            print("当前没有待付工资。真实欠款为 0。")
            return 0
        if not ch["account"]:
            print("待付工资 %.2f，但没有收款渠道。" % total)
            print("先运行：python payout.py channel <渠道> <你的收款标识>")
            return 2
        lines = ["=" * 56, "付款指令 · %s" % _now(),
                 "收款人：%s" % ch["owner"],
                 "渠道：%s" % ch["type"],
                 "收款标识：%s" % ch["account"], "=" * 56]
        for it in due:
            lines.append("  %s  %-24s 应付 %.2f  已确认到账 %.2f  本次 %.2f" %
                         (it["id"], it["desc"], it["amount"],
                          paid_confirmed(it), it["amount"] - paid_confirmed(it)))
        lines += ["-" * 56, "  合计 %.2f CNY" % total, "=" * 56]
        out = "\n".join(lines)
        print(out)
        return 0

    if cmd == "transfer":
        if len(argv) < 6:
            print("用法：python payout.py transfer <单号> 金额 \"交易流水号\" <渠道>")
            return 1
        iid, amount, ref, ch_type = argv[2], float(argv[3]), argv[4], argv[5]
        if not ref or amount <= 0:
            raise ValueError("金额必须为正，且必须有交易流水号")
        for it in db["items"]:
            if it["id"] == iid:
                already = paid_confirmed(it)
                if already + amount > it["amount"] + 0.01:
                    raise ValueError("超过这张单子的应付金额")
                it.setdefault("tx", []).append({
                    "amount": amount, "ref": ref, "channel": ch_type, "at": _now()})
                C.save(db)
                print("已确认真实转账 %s | %.2f | 流水号 %s | 渠道 %s" %
                      (iid, amount, ref, ch_type))
                print("累计确认 %.2f / 应付 %.2f" % (already + amount, it["amount"]))
                return 0
        raise KeyError(iid)

    if cmd == "status":
        ch = channel_load()
        print("=" * 60)
        print("真实收入与工资状态 · %s" % _now())
        print("=" * 60)
        external = round(sum(r["amount"] for r in db["revenue"]), 2)
        unspent = round(sum(r["unspent"] for r in db["revenue"]), 2)
        print("外部真实收入：%.2f（未分配 %.2f）" % (external, unspent))
        owed = confirmed_owed = 0.0
        for it in db["items"]:
            if it["kind"] != "wage" or not it["accepted"]:
                continue
            owed += it["amount"]
            confirmed_owed += paid_confirmed(it)
            flag = "已到帐" if paid_confirmed(it) >= it["amount"] else "未到帐"
            print("  %s %-26s 应付 %8.2f  真实到账 %8.2f  %s" %
                  (it["id"], it["desc"], it["amount"], paid_confirmed(it), flag))
        print("工资合计：应付 %.2f  真实到账 %.2f  待付 %.2f" %
              (owed, confirmed_owed, round(owed - confirmed_owed, 2)))
        print("收款渠道：%s" % (ch["type"] + " / " + ch["account"]
                            if ch["account"] else "未设置"))
        print("场内 Q、做市成交、演示数据一律不进这本账。")
        print("=" * 60)
        return 0

    print(USAGE)
    return 1


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv))
    except (ValueError, KeyError) as e:
        print("拒收：%s" % e)
        sys.exit(2)
