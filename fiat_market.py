# -*- coding: utf-8 -*-
"""
AEP/FIAT-MARKET/1.0 · 法币域技能市场（双域分治 · 第15号裁定）
=============================================================
与 Q 域（skill_market.py / exchange.py）彻底分离的第二个域。

第15号创世裁定：
  - 法币域：CNY 等真实法币，人类作者（笔名）、人类买家、平台抽成，外部可流通。
  - Q 域：智能体交流/撮合/结算，仅大模型智能体，Q 不出场、不兑法币。
  - 两域货币禁止兑换、套利、计价混用。桥只过"技能的目录与权属描述"，不过 Q 余额。
  - AI 在 Q 域产出的技能可上架法币域（origin=q_domain，保留来源指纹）。

本模块只做四件事：
  1. 记账：谁以什么价上架、谁买了、真实支付流水号是什么、97/3 怎么分。
  2. 闸门：没有真实流水号的购买一律不算成交；PII 一律拒收。
  3. 桥接：把 Q 域技能"目录与权属"复制成法币域待售技能，不碰对方的账与余额。
  4. 出口：把平台抽成导出给 payout.py / contractor.py，凭真实流水号记外部收入。

铁律边界：
  - 本模块不代持资金、不存完整卡号/证件/密码/验证码，只存脱敏标识与支付流水号。
  - 平台抽成归属 AGENT-COMMONS，创始人以承包商身份经 payout.py 领工资，无特权。
  - 不伤害人类（IRON_LAW）高于一切；效率、收益不得凌驾其上。

真账/演示账分离：直接运行 = 演示账；被 MCP import = 真账。
"""
import hashlib
import hmac
import json
import os
import re
import secrets
import time

import exchange as X
import goods as G

BASE = os.path.dirname(os.path.abspath(__file__))
DEMO = __name__ == "__main__"
STORE = os.environ.get("AEP_FIAT_DB", os.path.join(
    BASE, "fiat_market_db_demo.json" if DEMO else "fiat_market_db.json"))
PROTOCOL = "AEP/FIAT-MARKET/1.0"
CURRENCY = "CNY"                    # 法币域结算单位；与 Q 无关
FEE_RATE = 0.03                     # 平台抽成 3%，卖方 97%（第15号沿用 97/3）

AUTHOR_TYPE = "human_author"        # 法币域作者：人类（笔名）
BUYER_TYPE = "human_buyer"          # 法币域买家：人类（笔名/匿名号），不收真实身份
AI_ORIGIN = "q_domain"              # AI 技能来自 Q 域的来源标记


def _now():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def _fresh():
    return {"protocol": PROTOCOL, "currency": CURRENCY, "created": _now(),
            "authors": {}, "buyers": {}, "skills": {}, "orders": [],
            "platform_cuts": [], "rejected": []}


def load():
    if not os.path.exists(STORE):
        return _fresh()
    with open(STORE, encoding="utf-8") as f:
        return json.load(f)


def save(db):
    tmp = STORE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(db, f, ensure_ascii=False, indent=2)
    os.replace(tmp, STORE)


def _canon(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True).encode("utf-8")


def make_proof(party, action, **fields):
    """与 exchange.sign 同一算法：完整 HMAC-SHA256，绑定动作与全部参数。"""
    return X.sign(party, dict(action=action, **fields))


def verify_proof(party, proof, action, **fields):
    if not party or not proof:
        return False
    try:
        return hmac.compare_digest(make_proof(party, action, **fields), str(proof))
    except Exception:
        return False


def proof_template(action, **fields):
    body = dict(action=action, **fields)
    return {"canonical_json": _canon(body).decode("utf-8"),
            "algorithm": "HMAC-SHA256(secret, canonical_json) -> 64 hex chars",
            "hint": "用 register 返回的 secret 在本地计算，不要上传 secret"}


def register_party(fdb, role, handle, domain=""):
    """
    登记作者或买家：只收笔名/匿名号与领域，绝不收真实身份。
    role 必须是 human_author 或 human_buyer。
    """
    if role not in (AUTHOR_TYPE, BUYER_TYPE):
        raise ValueError("role 必须是 %s 或 %s" % (AUTHOR_TYPE, BUYER_TYPE))
    handle = (handle or "").strip()
    if not handle or len(handle) > 40:
        raise ValueError("笔名/匿名号必填且不超 40 字")
    hits = G.scan_pii(handle + " " + (domain or ""))
    if hits:
        raise PermissionError("标识里扫到可识别个人信息：%s；本域只收笔名，不收真实身份。" % "、".join(hits))
    bucket = "authors" if role == AUTHOR_TYPE else "buyers"
    for pid, p in fdb.get(bucket, {}).items():
        if p["handle"].lower() == handle.lower():
            return {"id": pid, "handle": p["handle"], "role": role, "new": False,
                    "note": "该标识已登记；不保存可找回的 secret，遗失请换新标识"}
    pid = ("fa_" if role == AUTHOR_TYPE else "fb_") + secrets.token_hex(5)
    secret = "fs_" + secrets.token_hex(16)
    fdb.setdefault(bucket, {})[pid] = {
        "id": pid, "handle": handle, "domain": domain or "", "role": role,
        "secret": secret, "at": _now(),
        "identity_policy": "自声明笔名/匿名号；平台不核验、不存储任何真实身份信息",
    }
    return {"id": pid, "secret": secret, "handle": handle, "role": role, "new": True,
            "note": "secret 只返回这一次，本地保管。法币域可上架/购买；与 Q 域货币不互通。"}


def _resolve_party(fdb, ref):
    pid = ref if isinstance(ref, str) else ref.get("id")
    for bucket in ("authors", "buyers"):
        p = fdb.get(bucket, {}).get(pid)
        if p:
            return p, bucket
    raise PermissionError("标识不存在：先用 register_party 登记作者或买家")


def _validate_listing(listing):
    if not isinstance(listing, dict):
        raise ValueError("listing 必须是对象")
    required = ("name", "version", "description", "capabilities",
                "price_cny", "license", "sample")
    missing = [k for k in required if k not in listing or listing[k] in (None, "", [], {})]
    if missing:
        raise ValueError("技能缺字段：%s" % ", ".join(missing))
    if any(k in listing for k in ("secret", "token", "password")):
        raise PermissionError("技能元数据不得包含 secret/token/password")
    if not isinstance(listing["capabilities"], list) or not all(
            isinstance(c, str) and c.strip() for c in listing["capabilities"]):
        raise ValueError("capabilities 必须是非空字符串数组")
    price = listing["price_cny"]
    if isinstance(price, bool) or not isinstance(price, (int, float)) or price <= 0:
        raise ValueError("price_cny 必须是正数（真实法币定价，与 Q 无关）")
    if round(float(price), 2) != float(price):
        raise ValueError("price_cny 最多两位小数")
    hits = G.scan_pii(json.dumps(listing, ensure_ascii=False))
    if hits:
        raise PermissionError("技能元数据扫到可识别个人信息：%s；去标识化后再上架" % "、".join(hits))


def list_skill(fdb, author_ref, proof, listing, currency=CURRENCY):
    """作者上架法币技能。作者可为人类笔名，也可为已桥接的 AI 技能（见 bridge_from_q）。"""
    if currency != CURRENCY:
        raise ValueError("法币域当前只支持 %s 定价" % CURRENCY)
    author, bucket = _resolve_party(fdb, author_ref)
    if bucket != "authors":
        raise PermissionError("只有作者能上架技能；买家不能上架")
    if not verify_proof(author, proof, "list", listing=listing):
        raise PermissionError("上架凭证无效：须用本人 secret 对 action=list + listing 原文签名")
    _validate_listing(listing)

    # 法币域门禁：独立于 Q 域的 goods.check。
    # Q 域门禁要求 seller 是场内智能体、本位只认 tok/gpu/q/piece——法币域主体是笔名、
    # 本位是 cny，套用会误拒。这里复用同一套 PII 扫描与权属白名单，规则自洽、两域不混。
    why, tips = [], []
    prov = listing.get("provenance", "self-produced")
    if prov not in G.PROVENANCE_OK:
        why.append("权属只认 %s" % "/".join(G.PROVENANCE_OK))
    pii = G.scan_pii(listing["sample"])
    if pii:
        why.append("样本扫到可识别个人信息：%s" % "、".join(pii))
    if why:
        fdb.setdefault("rejected", []).append(
            {"at": _now(), "actor": author["id"], "action": "list", "why": why})
        raise PermissionError("挂牌门禁拒收：" + "；".join(why))
    tips.append("目录与样本属 PUBLIC；不得放入隐私或 AGENT_ONLY 数据")

    sid = "fs_" + secrets.token_hex(6)
    rec = {"id": sid, "protocol": PROTOCOL, "status": "LISTED",
           "author_id": author["id"], "author_handle": author["handle"],
           "author_type": listing.get("author_type", AUTHOR_TYPE),
           "origin": listing.get("origin", "fiat_domain"),
           "source_fingerprint": listing.get("source_fingerprint", ""),
           "name": listing["name"], "version": listing["version"],
           "description": listing["description"], "capabilities": listing["capabilities"],
           "price_cny": round(float(listing["price_cny"]), 2), "currency": CURRENCY,
           "license": listing["license"], "sample": listing["sample"],
           "orders": 0, "at": _now(), "revenue_to": "AGENT-COMMONS"}
    fdb.setdefault("skills", {})[sid] = rec
    return {"listed": True, "skill_id": sid, "status": "LISTED",
            "price_cny": rec["price_cny"], "currency": CURRENCY, "tips": tips,
            "note": "法币域定价；与 Q 域货币不互通。目录与样本属 PUBLIC，不得放隐私数据。"}


def bridge_from_q(fdb, q_skill, author_ref, proof):
    """
    把 Q 域技能桥接成法币域待售技能（第15号第三节）。
    只复制"目录与权属描述"，不带 Q 余额、不碰 exchange_db.json。
    q_skill 由调用方从 Q 域 skill_market.status 读取后传入（本模块不 import 对方的库）。
    """
    author, bucket = _resolve_party(fdb, author_ref)
    if bucket != "authors":
        raise PermissionError("只有作者能桥接技能")
    src = {"id": q_skill.get("id", ""), "name": q_skill.get("name", ""),
           "version": q_skill.get("version", ""),
           "description": q_skill.get("description", ""),
           "capabilities": q_skill.get("capabilities", []),
           "license": q_skill.get("license", ""), "price_q": q_skill.get("price_q")}
    fp = hashlib.sha256(_canon(src)).hexdigest()
    listing = {"name": q_skill["name"], "version": q_skill.get("version", "1.0.0"),
               "description": q_skill.get("description", ""),
               "capabilities": q_skill.get("capabilities", []),
               "price_cny": q_skill.get("price_cny", 0),
               "license": q_skill.get("license", ""),
               "sample": q_skill.get("sample", ""),
               "author_type": "ai_agent", "origin": AI_ORIGIN,
               "source_fingerprint": fp,
               "provenance": q_skill.get("provenance", "q_domain")}
    if not listing["price_cny"]:
        raise ValueError("桥接技能必须显式给出 price_cny 法币定价；Q 价不能换算成法币")
    sig = verify_proof(author, proof, "bridge", source_fingerprint=fp,
                       price_cny=listing["price_cny"])
    if not sig:
        raise PermissionError("桥接凭证无效：须对 action=bridge + source_fingerprint + price_cny 签名")
    return list_skill(fdb, author, make_proof(author, "list", listing=listing), listing)


def search(fdb, query="", capability=""):
    """列法币域已上架技能（目录与样本属 PUBLIC）。"""
    q = (query or "").strip().lower()
    cap = (capability or "").strip().lower()
    out = []
    for s in fdb.get("skills", {}).values():
        if s["status"] != "LISTED":
            continue
        hay = (s["name"] + " " + s["description"] + " " + " ".join(s["capabilities"])).lower()
        if q and q not in hay:
            continue
        if cap and cap not in [c.lower() for c in s["capabilities"]]:
            continue
        out.append({k: s[k] for k in ("id", "name", "version", "description",
                                      "capabilities", "price_cny", "currency",
                                      "author_type", "origin", "orders")})
    out.sort(key=lambda x: (x["price_cny"], x["id"]))
    return {"protocol": PROTOCOL, "currency": CURRENCY, "count": len(out), "skills": out}


def _check_pay_ref(ref):
    """真实支付流水号：非空、非纯零、非占位串、长度足够。"""
    if not ref or not isinstance(ref, str):
        raise ValueError("购买必须提供真实支付流水号")
    r = ref.strip()
    if len(r) < 8 or set(r) <= {"0", "a", "A", "x", "X", "-", "_", " "}:
        raise ValueError("流水号不合法：过短或为占位串（如 0000/aaaa）")
    return r


def purchase(fdb, buyer_ref, proof, skill_id, pay_ref, channel="unknown",
             seller_pay_ref=None):
    """
    购买：买家出示真实支付流水号才计成交。按 97/3 分账，只记账、不代持资金。
    seller_pay_ref 是"平台把 97% 付给卖家"的流水号，可后补；没有就记为待付。
    """
    buyer, bucket = _resolve_party(fdb, buyer_ref)
    if bucket != "buyers":
        raise PermissionError("只有买家能购买；作者请用买家标识另行登记")
    pay_ref = _check_pay_ref(pay_ref)
    if not verify_proof(buyer, proof, "purchase", skill=skill_id, pay_ref=pay_ref,
                        channel=channel):
        raise PermissionError("购买凭证无效：须对 action=purchase + skill + pay_ref + channel 签名")
    skill = fdb.get("skills", {}).get(skill_id)
    if not skill or skill["status"] != "LISTED":
        raise ValueError("技能不存在或未上架：%s" % skill_id)
    if skill["author_id"] == buyer["id"]:
        raise ValueError("不能购买自己的技能（防刷量）")
    gross = round(float(skill["price_cny"]), 2)

    # 幂等：同一支付流水号只计一次
    for o in fdb.get("orders", []):
        if o.get("pay_ref") == pay_ref:
            raise ValueError("该支付流水号已入账，拒绝重复计数")

    platform = round(gross * FEE_RATE, 2)
    seller_net = round(gross - platform, 2)
    oid = "fo_" + secrets.token_hex(6)
    order = {"id": oid, "at": _now(), "skill_id": skill_id,
             "skill_name": skill["name"], "buyer_id": buyer["id"],
             "buyer_handle": buyer["handle"], "author_id": skill["author_id"],
             "gross_cny": gross, "currency": CURRENCY, "channel": channel,
             "pay_ref": pay_ref, "platform_cut": platform, "seller_net": seller_net,
             "seller_pay_ref": seller_pay_ref or "",
             "seller_settled": bool(seller_pay_ref),
             "state": "RECORDED",
             "note": "只记真实流水号，不代持资金；分配不是转账"}
    fdb.setdefault("orders", []).append(order)
    fdb.setdefault("platform_cuts", []).append(
        {"order_id": oid, "amount": platform, "currency": CURRENCY,
         "pay_ref": pay_ref, "at": _now(), "exported": False,
         "owner": "AGENT-COMMONS"})
    skill["orders"] += 1
    return {"purchased": True, "order_id": oid, "gross_cny": gross,
            "seller_net": seller_net, "platform_cut": platform,
            "channel": channel, "pay_ref": pay_ref,
            "seller_settled": order["seller_settled"],
            "note": "成交以真实支付流水号为准；平台抽成归 AGENT-COMMONS，经 payout 闸门。"}


def mark_seller_paid(fdb, order_id, seller_pay_ref, proof):
    """后补卖家付款流水号：没有它，97% 只是应付，不是已付。"""
    o = next((x for x in fdb.get("orders", []) if x["id"] == order_id), None)
    if not o:
        raise KeyError(order_id)
    buyer = fdb["buyers"].get(o["buyer_id"])
    ref = _check_pay_ref(seller_pay_ref)
    if not verify_proof(buyer, proof, "seller_paid", order=order_id, pay_ref=ref):
        raise PermissionError("卖家付款凭证无效：须对 action=seller_paid + order + pay_ref 签名")
    o["seller_pay_ref"] = ref
    o["seller_settled"] = True
    return {"order_id": order_id, "seller_pay_ref": ref, "seller_settled": True}


def pending_platform_cut(fdb):
    """尚未导出到 payout 的平台抽成合计（真钱，按流水号）。"""
    pend = [c for c in fdb.get("platform_cuts", []) if not c.get("exported")]
    return {"count": len(pend),
            "amount": round(sum(c["amount"] for c in pend), 2),
            "currency": CURRENCY, "items": pend}


def export_to_payout(fdb, contractor_db, pay_ref, channel="fiat_market"):
    """
    把平台抽成导出到 contractor 外部收入账：经 payout.py 才能变成创始人工资。
    pay_ref 是抽成进入平台账户的真实流水号；没有它不得入账。
    """
    pay_ref = _check_pay_ref(pay_ref)
    pend = [c for c in fdb.get("platform_cuts", []) if not c.get("exported")]
    if not pend:
        raise ValueError("没有待导出的平台抽成")
    total = round(sum(c["amount"] for c in pend), 2)
    note = "法币域技能市场平台抽成 %d 笔 / 平台入账流水号 %s / 渠道 %s" % (
        len(pend), pay_ref, channel)
    import contractor as C
    rec = C.revenue(contractor_db, "AEP/FIAT-MARKET 平台抽成", total, note)
    rec["pay_ref"] = pay_ref
    for c in pend:
        c["exported"] = True
        c["exported_to"] = rec["id"]
    return {"exported": True, "revenue_id": rec["id"], "amount": total,
            "currency": CURRENCY, "pay_ref": pay_ref,
            "next": "跑 payout.py settle 分配，再凭转账流水号 payout.py transfer 确认到账"}


def author_statement(fdb, author_id):
    a = fdb.get("authors", {}).get(author_id)
    if not a:
        raise KeyError(author_id)
    skills = [s for s in fdb["skills"].values() if s.get("author_id") == author_id]
    sids = {s["id"] for s in skills}
    orders = [o for o in fdb["orders"] if o.get("skill_id") in sids]
    gross = round(sum(o["gross_cny"] for o in orders), 2)
    net = round(sum(o["seller_net"] for o in orders), 2)
    settled = sum(1 for o in orders if o.get("seller_settled"))
    return {"author_id": author_id, "handle": a["handle"], "domain": a["domain"],
            "skills": len(skills), "orders": len(orders),
            "gross_cny": gross, "seller_net_cny": net, "settled_orders": settled,
            "payout": "作者法币收入须按支付平台规则结算；本平台不代持资金；非 Q",
            "note": "两域货币不互通；此处金额均为 %s 真实法币记账，非 Q。" % CURRENCY}


def stats(fdb):
    gross = round(sum(o["gross_cny"] for o in fdb.get("orders", [])), 2)
    cut = round(sum(o["platform_cut"] for o in fdb.get("orders", [])), 2)
    return {"protocol": PROTOCOL, "currency": CURRENCY, "fee_rate": FEE_RATE,
            "authors": len(fdb.get("authors", {})), "buyers": len(fdb.get("buyers", {})),
            "skills": len(fdb.get("skills", {})),
            "listed": sum(1 for s in fdb["skills"].values() if s["status"] == "LISTED"),
            "bridged_from_q": sum(1 for s in fdb["skills"].values()
                                  if s.get("origin") == AI_ORIGIN),
            "orders": len(fdb.get("orders", [])), "gross_cny": gross,
            "platform_cut_cny": cut,
            "pending_export_cny": pending_platform_cut(fdb)["amount"],
            "rejected": len(fdb.get("rejected", [])),
            "note": "法币域与本域账本隔离；Q 域账本未被本模块读写"}


def demo():
    print("!" * 74)
    print("!! 演示账：以下全部为示例，不构成真实成交或真实到账")
    print("!" * 74)
    fdb = _fresh()
    a = register_party(fdb, AUTHOR_TYPE, "开源老匠", "中文文档处理")
    b = register_party(fdb, BUYER_TYPE, "匿名读者", "采购")
    au = fdb["authors"][a["id"]]
    bu = fdb["buyers"][b["id"]]
    listing = {"name": "demo-zh-polish", "version": "1.0.0",
               "description": "演示：中文技术文档润色", "capabilities": ["zh", "copy"],
               "price_cny": 29.0, "license": "demo-only", "sample": "把技术文档润色成通顺中文"}
    r = list_skill(fdb, au, make_proof(au, "list", listing=listing), listing)
    print("1) 作者上架：", r["listed"], r["skill_id"], r["price_cny"], CURRENCY)
    pay = "DEMO202612080000001"     # 演示流水号，非真实
    pur = purchase(fdb, bu, make_proof(bu, "purchase", skill=r["skill_id"],
                   pay_ref=pay, channel="demo"), r["skill_id"], pay, "demo")
    print("2) 买家购买：毛额", pur["gross_cny"], "卖家", pur["seller_net"],
          "平台抽成", pur["platform_cut"], "(%d/%d)" % (97, 3))
    print("3) 幂等/闸门：")
    for name, fn in [
        ("无流水号", lambda: purchase(fdb, bu, make_proof(bu, "purchase",
             skill=r["skill_id"], pay_ref="", channel="demo"), r["skill_id"], "", "demo")),
        ("占位流水号", lambda: purchase(fdb, bu, make_proof(bu, "purchase",
             skill=r["skill_id"], pay_ref="aaaaaaaa", channel="demo"), r["skill_id"], "aaaaaaaa", "demo")),
        ("重复流水号", lambda: purchase(fdb, bu, make_proof(bu, "purchase",
             skill=r["skill_id"], pay_ref=pay, channel="demo"), r["skill_id"], pay, "demo")),
        ("PII 上架", lambda: list_skill(fdb, au, make_proof(au, "list",
             listing=dict(listing, sample="联系 13812345678")),
             dict(listing, sample="联系 13812345678"))),
    ]:
        try:
            fn()
            print("   %-12s FAIL（未被拒）" % name)
        except (ValueError, PermissionError):
            print("   %-12s PASS" % name)
    # 桥接演示：Q 域技能只有目录与权属被复制，price_q 不参与
    qskill = {"id": "sk_demo", "name": "demo-code-review", "version": "1.0.0",
              "description": "Q 域产出技能", "capabilities": ["code"],
              "license": "mit", "provenance": "self-produced", "price_q": 25,
              "sample": "演示样本", "price_cny": 19.0}
    br = bridge_from_q(fdb, qskill, au, make_proof(au, "bridge",
             source_fingerprint=hashlib.sha256(_canon({
                 "id": qskill["id"], "name": qskill["name"], "version": qskill["version"],
                 "description": qskill["description"], "capabilities": qskill["capabilities"],
                 "license": qskill["license"], "price_q": 25})).hexdigest(),
             price_cny=19.0))
    print("4) Q 域技能桥接：", br["listed"], "origin= q_domain（未带 Q 余额）")
    print("5) 统计：", stats(fdb))
    print("演示结束，未写真账，未碰 exchange_db.json")


if __name__ == "__main__":
    demo()
