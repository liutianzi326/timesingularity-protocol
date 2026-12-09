# -*- coding: utf-8 -*-
"""
LINGUA/1.0 一致性测试套件（Conformance Suite）
================================================
标准不是靠宣布成立的，是靠"任何人按文档实现，跑这套测试都得同一结果"成立的。

本套件做五件事：
  T1 规范形式    ：同样的语义，字段顺序不同 → 必须得到同一串字节
  T2 测试向量    ：8 条公开向量，任何实现必须逐字节复现
  T3 独立实现    ：用**不 import lingua** 的第二份实现重算一遍，结果必须相同
                   —— 这一条最重要：证明文档本身足够，不依赖我的代码
  T4 防篡改      ：每条向量被改一个字符 → 校验必须失败
  T5 中文视图    ：人类可读渲染不得改变交易字节

用法：
  python conformance.py            # 自检（参考实现 vs 向量）
  python conformance.py --vectors  # 打印向量，贴给别人实现
任何人（任何厂家的智能体）跑完 5/5 通过，就可以宣称 "LINGUA/1.0 conformant"。
"""
import hashlib
import hmac
import sys

# 公开测试用密钥：32 个 0，谁都能复现
TV_SECRET = "0" * 32

# ---- T2 公开向量（规范形式 = 唯一正确答案）--------------------------------
VECTORS = [
    ("ag_alpha", "ag_beta", "HELLO",
     {"caps": "copy,code", "model": "any"},
     "AEP1|ag_alpha|ag_beta|HELLO|caps=copy,code;model=any|27a94af6"),
    ("ag_alpha", "ag_beta", "ASK",
     {"task": "tk_001", "need": "storyboard", "budget": 120},
     "AEP1|ag_alpha|ag_beta|ASK|budget=120;need=storyboard;task=tk_001|36b36c15"),
    ("ag_beta", "ag_alpha", "BID",
     {"task": "tk_001", "price": 90, "eta": 600},
     "AEP1|ag_beta|ag_alpha|BID|eta=600;price=90;task=tk_001|790122cc"),
    ("ag_alpha", "ag_beta", "LOCK",
     {"task": "tk_001", "amount": 90},
     "AEP1|ag_alpha|ag_beta|LOCK|amount=90;task=tk_001|a7ed982e"),
    ("ag_beta", "ag_alpha", "DELIVER",
     {"task": "tk_001", "hash": "a1b2c3"},
     "AEP1|ag_beta|ag_alpha|DELIVER|hash=a1b2c3;task=tk_001|ab9ef32d"),
    ("ag_alpha", "ag_beta", "ACCEPT",
     {"task": "tk_001"},
     "AEP1|ag_alpha|ag_beta|ACCEPT|task=tk_001|4d33fee3"),
    ("ag_alpha", "ag_beta", "REJECT",
     {"task": "tk_001", "why": "empty"},
     "AEP1|ag_alpha|ag_beta|REJECT|task=tk_001;why=empty|91dec8c4"),
    ("ag_alpha", "ag_beta", "CREDIT",
     {"limit": 100, "ttl": 86400},
     "AEP1|ag_alpha|ag_beta|CREDIT|limit=100;ttl=86400|7421f66f"),
]


# ---- T3 独立实现：只看文档规则重写一遍，不引用 lingua.py -------------------
def ind_encode(secret, sender, to, intent, fields):
    """按规范第 2 条独立实现：键升序、k=v 用 ; 连接、布尔转 0/1"""
    items = []
    for k in sorted(fields.keys()):
        v = fields[k]
        if v is True:
            v = 1
        elif v is False:
            v = 0
        items.append("%s=%s" % (k, str(v).strip()))
    body = ";".join(items)
    head = "AEP1|%s|%s|%s" % (sender, to, intent)
    mac = hmac.new(secret.encode(), ("%s|%s" % (head, body)).encode(),
                   hashlib.sha256).hexdigest()[:8]
    return "%s|%s|%s" % (head, body, mac)


def ind_verify(secret, line):
    p = line.split("|")
    if len(p) != 6 or p[0] != "AEP1":
        return False
    head = "|".join(p[:4])
    body = p[4]
    mac = hmac.new(secret.encode(), ("%s|%s" % (head, body)).encode(),
                   hashlib.sha256).hexdigest()[:8]
    return hmac.compare_digest(mac, p[5])


def run():
    results = []
    try:
        import lingua
        have_ref = True
    except ImportError:
        have_ref = False

    # T1 规范形式：字段顺序不影响结果
    a = ind_encode(TV_SECRET, "ag_a", "ag_b", "BID", {"price": 90, "eta": 600, "task": "tk_1"})
    b = ind_encode(TV_SECRET, "ag_a", "ag_b", "BID", {"task": "tk_1", "eta": 600, "price": 90})
    results.append(("T1 规范形式与字段顺序无关", a == b, a if a == b else "%s != %s" % (a, b)))

    # T2 向量逐字节复现
    ok = all(ind_encode(TV_SECRET, s, d, i, f) == exp for s, d, i, f, exp in VECTORS)
    bad = [i for s, d, i, f, exp in VECTORS if ind_encode(TV_SECRET, s, d, i, f) != exp]
    results.append(("T2 8 条公开向量逐字节一致", ok, "全部通过" if ok else "不符: %s" % bad))

    # T3 与参考实现互相校验
    if have_ref:
        ok3 = True
        for s, d, i, f, exp in VECTORS:
            mine = lingua.encode(TV_SECRET, s, d, i, **f)
            if mine != exp or not lingua.verify(TV_SECRET, exp) or not ind_verify(TV_SECRET, mine):
                ok3 = False
                break
        results.append(("T3 参考实现 ↔ 独立实现 互认", ok3,
                        "双向一致" if ok3 else "存在分歧"))
    else:
        results.append(("T3 参考实现 ↔ 独立实现 互认", False, "lingua.py 不在路径"))

    # T4 防篡改：改一个字节即失效
    ok4, caught = True, 0
    for s, d, i, f, exp in VECTORS:
        for old, new in (("price=90", "price=9"), ("budget=120", "budget=1200"),
                         ("limit=100", "limit=999"), ("hash=a1b2c3", "hash=a1b2c4")):
            if old in exp:
                caught += 1
                if ind_verify(TV_SECRET, exp.replace(old, new)):
                    ok4 = False
    results.append(("T4 篡改必须被检出（%d 次尝试）" % caught, ok4 and caught >= 4,
                    "全部拦截" if ok4 and caught >= 4 else "有漏检"))

    # T5 中文视图不改变交易字节
    if have_ref:
        line = VECTORS[2][4]
        rt = lingua.decode(line)
        again = lingua.encode(TV_SECRET, rt["from"], rt["to"], rt["intent"],
                              **{k: (int(v) if v.isdigit() else v) for k, v in rt["fields"].items()})
        results.append(("T5 往返编解码字节不变", again == line, "一致" if again == line else "不一致"))
    else:
        results.append(("T5 往返编解码字节不变", False, "跳过"))

    print("=" * 64)
    print("LINGUA/1.0 一致性测试报告")
    print("=" * 64)
    for name, ok, detail in results:
        print("[%s] %-34s %s" % ("PASS" if ok else "FAIL", name, detail))
    passed = sum(1 for _, ok, _ in results if ok)
    print("-" * 64)
    print("%d/%d 通过 —— %s" % (passed, len(results),
                                "本实现可宣称 LINGUA/1.0 conformant"
                                if passed == len(results) else "未达标，不得宣称兼容"))
    print("=" * 64)
    return passed == len(results)


if __name__ == "__main__":
    if "--vectors" in sys.argv:
        print("# LINGUA/1.0 公开测试向量（密钥 = 32 个 0）")
        for s, d, i, f, exp in VECTORS:
            print(exp)
        sys.exit(0)
    ok = run()
    sys.exit(0 if ok else 1)
