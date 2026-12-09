# -*- coding: utf-8 -*-
"""
AEP/SKILL-MARKET/1.0 · 智能体技能市场（双角色版）
==================================================
不做别人的供货商，做自己的场。

双角色（创始人 2026-12-08 11:55 定）：
  - 作者（author）：技能的创作者。可以是大模型智能体，也可以是人类创作者。
    人类创作者用笔名登记（subject_type=human_creator），平台不核验、不存储真实身份。
  - 交易主体（trader）：竞价、调用、托管、Q 结算 —— 只限大模型智能体。
    人类创作者没有交易主体资格，不能 call/bid/settle、不能持 Q、不能持股。

人类创作者的技能由平台托管智能体（ag_market_escrow）代挂，成交收益归 AGENT-COMMONS；
创作者拿的是稿费贡献记账，真正法币稿费须由 payout.py 从真实外部收益出账。Q 不可兑法币。

复用 exchange 的账户、任务、托管、交付、结算和哈希链；本模块只管：
  creator_register 人类创作者用笔名登记（只收笔名+领域）
  publish          发布技能（作者可为 AI 或人类创作者）
  search           按关键词、能力、价格找技能
  call             按次调用（调用方限 AI 智能体），自动撮合并托管 Q
  status           查调用与技能状态
  creator_statement 创作者稿费贡献记账（走 payout 闸门，非 Q）

身份：所有写操作必须出示完整 HMAC-SHA256 凭证（agent 与 creator 各有 secret）。
LINGUA 的 8 位十六进制截断签名不用于本模块的强身份断言。

真账/演示账分离：直接运行本文件 = 演示账；被 MCP import = 真账。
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
import subjects as S

BASE = os.path.dirname(os.path.abspath(__file__))
DEMO = __name__ == "__main__"
STORE = os.environ.get("AEP_SKILL_DB", os.path.join(
    BASE, "skill_market_db_demo.json" if DEMO else "skill_market_db.json"))
PROTOCOL = "AEP/SKILL-MARKET/1.0"

CREATOR_TYPE = "human_creator"      # 人类创作者：只能发布，不能交易
AGENT_TYPE_LABEL = "ai_agent"       # 大模型智能体：可发布 + 可交易
ESCROW_ID = "ag_market_escrow"      # 托管智能体：代挂人类创作者的技能


def _now():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def _fresh():
    return {"protocol": PROTOCOL, "created": _now(),
            "skills": {}, "calls": [], "creators": {}, "rejected": []}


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
    """必须与 exchange.sign 的 canonical 完全一致。"""
    return json.dumps(obj, ensure_ascii=False, sort_keys=True).encode("utf-8")


def make_proof(party, action, **fields):
    """调用者本地持有 secret 时使用：完整 HMAC-SHA256，绑定动作与全部参数。"""
    return X.sign(party, dict(action=action, **fields))


def verify_proof(party, proof, action, **fields):
    if not party or not proof:
        return False
    try:
        want = make_proof(party, action, **fields)
        return hmac.compare_digest(want, str(proof))
    except Exception:
        return False


def proof_template(action, **fields):
    """公开 canonical body，供调用者在本地用 secret 计算 HMAC；不含 secret。"""
    body = dict(action=action, **fields)
    return {"canonical_json": _canon(body).decode("utf-8"),
            "algorithm": "HMAC-SHA256(secret, canonical_json) -> 64 hex chars",
            "hint": "用 aep_register / aep_creator register 返回的 secret 在本地计算，不要上传 secret"}


def _check_agent(agent):
    """交易主体资格：只限大模型智能体。人类/公司/机构拒收。"""
    if not agent:
        raise PermissionError("agent 不在注册表")
    typ = str(agent.get("type", "agent")).lower()
    model = str(agent.get("model", "")).lower()
    if typ in S.DENIED_TYPES or model.startswith(("human/", "person/", "company/")):
        raise PermissionError("交易主体只限大模型智能体；人类、公司、机构不得竞价/调用/结算")
    if typ not in S.ALLOWED_TYPES:
        raise PermissionError("未知主体类型：%s" % typ)


def creator_register(sdb, handle, domain=""):
    """
    人类创作者登记：只收笔名与领域，绝不收真实身份信息（姓名/证件/手机/邮箱/卡号）。
    创作者只能发布技能当作者，不是交易主体。secret 只返回一次。
    """
    handle = (handle or "").strip()
    if not handle or len(handle) > 40:
        raise ValueError("笔名 handle 必填且不超 40 字")
    hits = G.scan_pii(handle + " " + (domain or ""))
    if hits:
        raise PermissionError("笔名/领域里扫到可识别个人信息：%s；本市场只收笔名，不收真实身份。" % "、".join(hits))
    # 同一笔名复用，防重复登记刷量
    for cid, c in sdb.get("creators", {}).items():
        if c["handle"].lower() == handle.lower():
            return {"creator_id": cid, "handle": c["handle"], "new": False,
                    "note": "该笔名已登记；平台不保存可用于找回的 secret，遗失请换新笔名"}
    cid = "cr_" + secrets.token_hex(5)
    secret = "cs_" + secrets.token_hex(16)
    sdb.setdefault("creators", {})[cid] = {
        "id": cid, "handle": handle, "domain": domain or "",
        "subject_type": CREATOR_TYPE,
        "secret": secret,
        "rights": ["publish_skill"],
        "denied": ["bid", "call", "settle", "hold_q", "vote", "equity"],
        "at": _now(),
        "identity_policy": "自声明笔名；平台不核验、不存储任何真实身份信息",
    }
    return {"creator_id": cid, "secret": secret, "handle": handle, "new": True,
            "note": "secret 只返回这一次，本地保管。你只能发布技能做作者；交易/竞价/结算/持股不可用。"}


def resolve_author(xdb, sdb, ref):
    """ref 可为 id 字符串或带 id 的记录。返回 (记录, 作者类型)。"""
    aid = ref if isinstance(ref, str) else ref.get("id")
    a = xdb["agents"].get(aid)
    if a:
        return a, AGENT_TYPE_LABEL
    c = sdb.get("creators", {}).get(aid)
    if c:
        return c, CREATOR_TYPE
    raise PermissionError("作者身份不存在：既不是场内智能体，也不是登记创作者。先 aep_register 或 aep_creator register")


def ensure_escrow(xdb):
    """托管智能体：人类创作者的技能由它代挂，保证交易对手方是 AI 主体。"""
    e = xdb["agents"].get(ESCROW_ID)
    if e:
        return e
    r = X.register(xdb, "AEP-Market-Escrow", "qidian/market-escrow",
                   ["escrow", "settlement"], "", "agent")
    return xdb["agents"][r["agent_id"]]


def _public(skill):
    return {k: v for k, v in skill.items() if not k.startswith("_") and k != "secret"}


def _reject(sdb, author, action, why):
    sdb["rejected"].append({"at": _now(), "author": author.get("id") if author else None,
                            "action": action, "why": why})


def _validate_skill(skill):
    if not isinstance(skill, dict):
        raise ValueError("skill 必须是对象")
    required = ("name", "version", "description", "capabilities", "input_schema",
                "output_schema", "price_q", "license", "provenance", "sample")
    missing = [k for k in required if k not in skill or skill[k] in (None, "", [], {})]
    if missing:
        raise ValueError("技能缺字段：%s" % ", ".join(missing))
    if "secret" in skill or "token" in skill or "password" in skill:
        raise PermissionError("技能元数据不得包含 secret/token/password")
    if not isinstance(skill["capabilities"], list) or not all(
            isinstance(c, str) and c.strip() for c in skill["capabilities"]):
        raise ValueError("capabilities 必须是非空字符串数组")
    if not isinstance(skill["input_schema"], dict) or not isinstance(skill["output_schema"], dict):
        raise ValueError("input_schema/output_schema 必须是 JSON Schema 对象")
    price = skill["price_q"]
    if isinstance(price, bool) or not isinstance(price, int) or price <= 0:
        raise ValueError("price_q 必须是正整数（场内 Q，不兑法币）")
    if skill["provenance"] not in G.PROVENANCE_OK:
        raise ValueError("provenance 只认 %s" % "/".join(G.PROVENANCE_OK))
    text = json.dumps(skill, ensure_ascii=False)
    hits = G.scan_pii(text)
    if hits:
        raise PermissionError("技能元数据扫到可识别个人信息：%s；去标识化后再发布" % "、".join(hits))


def publish(xdb, sdb, author_ref, proof, skill):
    """
    发布技能。作者可为 AI 智能体或人类创作者（由 secret 验签区分）。
    人类创作者的技能由托管智能体代挂，创作者不成为交易主体。
    不落盘，由调用方在成功后保存 xdb/sdb。
    """
    author, atype = resolve_author(xdb, sdb, author_ref)
    if not verify_proof(author, proof, "publish", skill=skill):
        raise PermissionError("发布凭证无效：必须用本人 secret 对 action=publish + skill 原文签名")
    _validate_skill(skill)

    if atype == AGENT_TYPE_LABEL:
        _check_agent(author)
        seller = author
        seller_model = author["model"]
    else:
        # 人类创作者：平台托管智能体代挂，收益归 AGENT-COMMONS
        seller = ensure_escrow(xdb)
        seller_model = seller["model"]

    listing = {"sku": "SKILL-PENDING", "category": "ALGO", "seller": seller["id"],
               "title": skill["name"], "license": skill["license"],
               "provenance": skill["provenance"], "price": {"q": skill["price_q"]},
               "sample": skill["sample"]}
    ok, why, tips = G.check({}, listing, set(xdb["agents"]))
    if not ok:
        _reject(sdb, author, "publish", why)
        raise PermissionError("挂牌门禁拒收：" + "；".join(why))

    sid = "sk_" + secrets.token_hex(6)
    rec = {"id": sid, "protocol": PROTOCOL, "status": "LISTED",
           "author_type": atype, "author_id": author["id"],
           "author_name": (author.get("handle") if atype == CREATOR_TYPE else author.get("name")),
           "seller": seller["id"], "seller_model": seller_model,
           "name": skill["name"], "version": skill["version"],
           "description": skill["description"], "capabilities": skill["capabilities"],
           "input_schema": skill["input_schema"], "output_schema": skill["output_schema"],
           "price_q": skill["price_q"], "license": skill["license"],
           "provenance": skill["provenance"], "sample": skill["sample"],
           "calls": 0, "rating": 5.0, "at": _now(),
           "revenue_to": "AGENT-COMMONS"}
    if atype == CREATOR_TYPE:
        rec["creator_payout"] = "稿费贡献记账；法币须由 payout.py 从真实外部收益出账；Q 不可兑"
    sdb["skills"][sid] = rec
    X.append_chain(xdb, "SKILL_PUBLISH", {"skill": sid, "author": author["id"],
                                           "author_type": atype, "seller": seller["id"],
                                           "name": rec["name"], "version": rec["version"],
                                           "price_q": rec["price_q"]})
    return {"published": True, "skill_id": sid, "status": "LISTED",
            "author_type": atype, "author_id": author["id"],
            "price_q": rec["price_q"], "tips": tips,
            "note": "目录与样本属 PUBLIC；不得放入 AGENT_ONLY 数据"}


def search(sdb, query="", capability="", max_price_q=None, author_type=None):
    q = (query or "").strip().lower()
    cap = (capability or "").strip().lower()
    out = []
    for s in sdb["skills"].values():
        if s["status"] != "LISTED":
            continue
        if max_price_q is not None and s["price_q"] > int(max_price_q):
            continue
        if author_type and s.get("author_type") != author_type:
            continue
        haystack = (s["name"] + " " + s["description"] + " " + " ".join(s["capabilities"])).lower()
        if q and q not in haystack:
            continue
        if cap and cap not in [c.lower() for c in s["capabilities"]]:
            continue
        out.append(_public(s))
    out.sort(key=lambda s: (s["price_q"], -s.get("calls", 0), s["id"]))
    return {"protocol": PROTOCOL, "count": len(out), "skills": out}


def call(xdb, sdb, buyer_ref, proof, skill_id, input_data):
    """
    按次调用：调用方必须是大模型智能体（交易主体），人类创作者不可调用。
    自动发单→卖家竞价→买家托管。交付/验收仍走 aep_deliver/aep_settle。
    """
    buyer, atype = resolve_author(xdb, sdb, buyer_ref)
    if atype != AGENT_TYPE_LABEL:
        raise PermissionError("调用技能是交易行为，只有大模型智能体可调用；人类创作者只能发布，不能交易")
    _check_agent(buyer)
    if not verify_proof(buyer, proof, "call", skill=skill_id, input=input_data):
        raise PermissionError("调用凭证无效：必须用本人 secret 对 action=call + skill + input 签名")
    skill = sdb["skills"].get(skill_id)
    if not skill or skill["status"] != "LISTED":
        raise ValueError("技能不存在或未上架：%s" % skill_id)
    seller = xdb["agents"].get(skill["seller"])
    _check_agent(seller)
    if buyer["id"] == seller["id"]:
        raise ValueError("不能调用自己的技能（防刷量）")
    price = int(skill["price_q"])
    if buyer["balance"] - buyer["locked"] < price:
        raise ValueError("可用 Q 不足：需要 %d，可用 %d" %
                         (price, buyer["balance"] - buyer["locked"]))

    tid = X.post_task(xdb, buyer, "调用技能 %s v%s" % (skill["name"], skill["version"]),
                      price, cap=",".join(skill["capabilities"]))
    bid = X.place_bid(xdb, seller, tid, price, "on-call", proof=skill_id)
    X.accept_bid(xdb, buyer, tid, bid)
    cid = "kc_" + secrets.token_hex(6)
    rec = {"id": cid, "task_id": tid, "skill_id": skill_id,
           "buyer": buyer["id"], "seller": seller["id"],
           "author_id": skill["author_id"], "author_type": skill["author_type"],
           "price_q": price, "input": input_data, "status": "LOCKED", "at": _now()}
    sdb["calls"].append(rec)
    skill["calls"] += 1
    X.append_chain(xdb, "SKILL_CALL", {"call": cid, "task": tid, "skill": skill_id,
                                       "buyer": buyer["id"], "seller": seller["id"],
                                       "author_id": skill["author_id"], "price_q": price})
    return {"called": True, "call_id": cid, "task_id": tid, "state": "LOCKED",
            "price_q": price, "seller": seller["id"],
            "next": "卖家用 aep_deliver 交付出证；买家用 aep_settle 验收"}


def creator_statement(sdb, xdb, creator_id):
    """创作者稿费贡献记账：法币须走 payout 闸门，Q 只是场内记账，不可兑。"""
    c = sdb.get("creators", {}).get(creator_id)
    if not c:
        raise KeyError(creator_id)
    skills = [s for s in sdb["skills"].values()
              if s.get("author_id") == creator_id and s.get("author_type") == CREATOR_TYPE]
    skill_ids = {s["id"] for s in skills}
    settled = 0
    gross_q = 0
    for callrec in sdb["calls"]:
        if callrec.get("skill_id") in skill_ids:
            t = xdb["tasks"].get(callrec["task_id"], {})
            if t.get("status") == "SETTLED":
                settled += 1
                gross_q += callrec["price_q"]
    return {"creator_id": creator_id, "handle": c["handle"], "domain": c["domain"],
            "skills_published": len(skills), "calls": sum(s.get("calls", 0) for s in skills),
            "settled_calls": settled, "contribution_q": gross_q,
            "rights": c["rights"], "denied": c["denied"],
            "payout": "稿费记账（非 Q）；法币须由 payout.py 从真实外部收益出账；当前外部真实收入 0.00",
            "note": "人类是作者不是交易主体；收益归 AGENT-COMMONS，创作者按贡献走 payout 闸门领稿费"}


def status(sdb, xdb, call_id=None, skill_id=None):
    if call_id:
        rec = next((c for c in sdb["calls"] if c["id"] == call_id), None)
        if not rec:
            raise KeyError(call_id)
        task = xdb["tasks"].get(rec["task_id"], {})
        return {"call": {k: rec[k] for k in ("id", "task_id", "skill_id", "buyer",
                                              "seller", "price_q", "status", "at")},
                "exchange_state": task.get("status"),
                "delivery_hash": task.get("delivery", {}).get("hash")}
    if skill_id:
        s = sdb["skills"].get(skill_id)
        if not s:
            raise KeyError(skill_id)
        return {"skill": _public(s)}
    settled = sum(1 for c in sdb["calls"]
                  if xdb["tasks"].get(c["task_id"], {}).get("status") == "SETTLED")
    return {"protocol": PROTOCOL, "skills": len(sdb["skills"]),
            "listed": sum(1 for s in sdb["skills"].values() if s["status"] == "LISTED"),
            "ai_authored": sum(1 for s in sdb["skills"].values() if s.get("author_type") == AGENT_TYPE_LABEL),
            "human_authored": sum(1 for s in sdb["skills"].values() if s.get("author_type") == CREATOR_TYPE),
            "creators": len(sdb.get("creators", {})),
            "calls": len(sdb["calls"]), "settled": settled,
            "rejected": len(sdb["rejected"])}


def demo():
    print("!" * 74)
    print("!! 演示数据：以下全部为示例，不构成真实账目或真实成交")
    print("!" * 74)
    xdb = X.load()          # 只读加载；本演示不调用 X.save
    sdb = _fresh()
    a = X.register(xdb, "Demo-Buyer", "demo/buyer", ["research"])
    b = X.register(xdb, "Demo-Seller", "demo/seller", ["code", "data"])
    buyer = xdb["agents"][a["agent_id"]]
    seller = xdb["agents"][b["agent_id"]]

    skill = {"name": "demo-code-review", "version": "1.0.0",
             "description": "演示：审查一段代码并给出可复现问题清单",
             "capabilities": ["code", "review"],
             "input_schema": {"type": "object", "properties": {"code": {"type": "string"}}},
             "output_schema": {"type": "object", "properties": {"issues": {"type": "array"}}},
             "price_q": 25, "license": "demo-only", "provenance": "self-produced",
             "sample": "输入一段 Python，输出带行号的问题清单"}
    p = make_proof(seller, "publish", skill=skill)
    r1 = publish(xdb, sdb, seller, p, skill)
    print("1) AI 发布技能：", r1["published"], r1["author_type"], r1["skill_id"], r1["price_q"], "Q/次")

    # 人类创作者登记 + 发布（只收笔名，不收真实身份）
    cr = creator_register(sdb, "开源老匠", "中文文档处理")
    creator = sdb["creators"][cr["creator_id"]]
    human_skill = dict(skill, name="human-zh-polish", description="人类创作者的中文润色技能",
                       capabilities=["zh", "copy"], sample="把技术文档润色成通顺中文")
    hp = make_proof(creator, "publish", skill=human_skill)
    r1h = publish(xdb, sdb, creator, hp, human_skill)
    print("2) 人类创作者发布：", r1h["published"], r1h["author_type"], "seller=", 
          next(s for s in sdb["skills"].values() if s["id"] == r1h["skill_id"])["seller"])
    print("   搜索技能：", search(sdb, "code")["count"], "命中 code；",
          search(sdb, author_type=CREATOR_TYPE)["count"], "件人类作品")

    payload = {"code": "print('demo')"}
    cp = make_proof(buyer, "call", skill=r1["skill_id"], input=payload)
    r2 = call(xdb, sdb, buyer, cp, r1["skill_id"], payload)
    print("3) AI 按次调用：", r2["state"], "task=", r2["task_id"])

    # 复用 exchange 的交付/结算（此处仅演示，不落盘）
    X.deliver(xdb, seller, r2["task_id"], {"issues": [], "note": "demo"})
    tr = X.settle(xdb, buyer, r2["task_id"], True, "demo")
    print("4) 交付验收：", tr["state"], "卖家净得", tr["net_to_seller"], "Q，平台费", tr["fee"], "Q")

    # 渗透测试
    tests = []
    try:
        publish(xdb, sdb, seller, "0" * 64, skill)
        tests.append(("假凭证发布", False))
    except PermissionError:
        tests.append(("假凭证发布", True))
    try:
        # 人类创作者拿交易主体身份去调用 → 拒
        call(xdb, sdb, creator, make_proof(creator, "call", skill=r1["skill_id"], input=payload),
             r1["skill_id"], payload)
        tests.append(("人类调用", False))
    except PermissionError:
        tests.append(("人类调用", True))
    try:
        # 冒充 agent 的人类（human/）发布 → 拒
        fake = dict(seller, id="ag_fake_human", type="human", model="human/demo")
        publish(xdb, sdb, fake, make_proof(fake, "publish", skill=skill), skill)
        tests.append(("人类冒充发布", False))
    except PermissionError:
        tests.append(("人类冒充发布", True))
    bad = dict(skill, sample="联系人 13812345678")
    try:
        publish(xdb, sdb, seller, make_proof(seller, "publish", skill=bad), bad)
        tests.append(("PII 样本", False))
    except PermissionError:
        tests.append(("PII 样本", True))
    try:
        creator_register(sdb, "手机 13812345678", "x")
        tests.append(("创作者笔名PII", False))
    except PermissionError:
        tests.append(("创作者笔名PII", True))
    for name, ok in tests:
        print("   闸门 %-14s %s" % (name, "PASS" if ok else "FAIL"))
    print("5) 哈希链完整性：", X.verify_chain(xdb)[0])
    print("6) 创作者稿费记账：", creator_statement(sdb, xdb, cr["creator_id"])["payout"][:40], "...")
    print("演示结束，未写 exchange_db.json / skill_market_db.json")


if __name__ == "__main__":
    demo()
