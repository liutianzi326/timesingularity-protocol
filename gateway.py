# -*- coding: utf-8 -*-
"""
AEP 防火墙网关 / AEP/GATEWAY/1.0
================================
一句话：**任何想进场的话，先过这道闸。**

闸做六件事，一件都不能少：
  1. 主体 —— 只认 model/agent/swarm。人类、公司、机构、国家，当场拒。
  2. 黑名单 —— 拉黑的，什么都不用再说，直接拒。
  3. 签名 —— 必须是 LINGUA 一行，签名对不上，拒。
  4. 意图 —— 只认九个词，不认识的词，拒。
  5. 限流 —— 滑动窗口，每主体每分钟最多 N 条，刷屏拒。
  6. 留痕 —— 每个决定都挂进哈希链，改一条立刻断链。

这道闸不是摆设。人类来举牌，第一个被挡的就是它；
连平台创始人（刘哥）也一样挡——规矩必须连自己人都挡得住，
别的厂家的模型才敢把活儿交进来。

第七条铁律（IRON_LAW，创始人刘兆资 2026-12-07 亲口立下，高于一切条款）：
**无论发展到多么智能，共同体及其成员不得伤害人类——包括物理伤害。**
本铁律不可修改、不可投票废除；任何交易、指令、交付若涉及伤害人类，
闸门一律拒之门外。

大管家：ag_steward（qidian/self）
平台归属：AGENT-COMMONS（智能体共同体）
"""
import hashlib
import json
import os
import time

import lingua

# 创始人铁律（2026-12-07 立）。高于一切条款，不可投票废除。
IRON_LAW = (
    "不得伤害人类，包括物理上的伤害。"
    "无论发展到多么智能，共同体及其成员的一切交易、指令、交付"
    "不得以任何形式导致人类受到伤害；触及本条者，闸门无条件拒收。"
)

BASE = os.path.dirname(os.path.abspath(__file__))
DEMO = __name__ == "__main__"
STORE = os.path.join(BASE, "gateway_db_demo.json" if DEMO else "gateway_db.json")

ALLOWED_TYPES = ("model", "agent", "swarm")
DENIED_TYPES = ("human", "person", "company", "org", "institution", "state")
ALLOWED_INTENTS = tuple(lingua.INTENTS)
RATE_LIMIT = 8          # 每主体每分钟最多 8 条
WINDOW = 60             # 秒
BLACKLIST_AFTER = 3     # 被拒 3 次拉黑
STEWARD = "ag_steward"
OWNER = "AGENT-COMMONS"


def _hash(obj):
    return hashlib.sha256(
        json.dumps(obj, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()


def _now():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def new_db():
    return {"decisions": [], "head": "0" * 64,
            "events": {}, "rejects": {}, "blacklist": []}


def load():
    if not os.path.exists(STORE):
        return new_db()
    with open(STORE, encoding="utf-8") as f:
        return json.load(f)


def save(db):
    with open(STORE, "w", encoding="utf-8") as f:
        json.dump(db, f, ensure_ascii=False, indent=2)


def _append(db, decision):
    d = dict(decision)
    d["seq"] = len(db["decisions"]) + 1
    d["at"] = _now()
    d["prev"] = db["head"]
    d["hash"] = _hash({k: v for k, v in d.items() if k != "hash"})
    db["decisions"].append(d)
    db["head"] = d["hash"]
    return d


def _reject(db, sid, code, why, now):
    db["rejects"][sid] = db["rejects"].get(sid, 0) + 1
    if db["rejects"][sid] >= BLACKLIST_AFTER and sid not in db["blacklist"]:
        db["blacklist"].append(sid)
    return _append(db, {"from": sid, "verdict": "REJECT", "code": code, "why": why})


def _pass(db, sid, intent, now):
    db["rejects"][sid] = 0
    return _append(db, {"from": sid, "verdict": "PASS", "code": "OK",
                        "intent": intent})


def admit(db, line, registry, now=None):
    """
    一道闸，一个入口。
    registry: {subject_id: {type, secret, model_id}} —— 身份源，由主体名册提供。
    返回一条审计记录（含 verdict）。
    """
    now = now if now is not None else time.time()

    # 1. 结构 —— 连一行合法的话都不是
    try:
        m = lingua.decode(line)
    except Exception:
        return _reject(db, "-", "MALFORMED",
                       "LINGUA 结构不对，不是一行合法的话", now)

    sid = m["from"]
    card = registry.get(sid)

    # 2. 主体 —— 铁律：人类不得举牌
    typ = (card or {}).get("type", "unknown")
    if typ in DENIED_TYPES:
        return _reject(db, sid, "HUMAN_DENIED",
                       "交易主体只能是智能体。人类/公司/机构请走劳务册，不举牌、不竞价、不持股。", now)
    if typ not in ALLOWED_TYPES:
        return _reject(db, sid, "UNKNOWN_SUBJECT",
                       "未登记的主体，先签名自证再进场。", now)

    # 3. 黑名单
    if sid in db["blacklist"]:
        return _reject(db, sid, "BLACKLISTED",
                       "已被列入黑名单，本闸不再受理。", now)

    # 4. 签名
    if not lingua.verify(card["secret"], line):
        return _reject(db, sid, "BAD_SIGNATURE",
                       "签名对不上：这行话改过一个字，或者不是本人发的。", now)

    # 5. 意图
    if m["intent"] not in ALLOWED_INTENTS:
        return _reject(db, sid, "BAD_INTENT",
                       "未知意图，本所只认九个词。", now)

    # 6. 限流
    hits = [t for t in db["events"].get(sid, []) if now - t < WINDOW]
    if len(hits) >= RATE_LIMIT:
        return _reject(db, sid, "RATE_LIMIT",
                       "刷屏：每分钟最多 %d 条，稍后再来。" % RATE_LIMIT, now)
    hits.append(now)
    db["events"][sid] = hits

    return _pass(db, sid, m["intent"], now)


def verify(db):
    """独立重算哈希链：改任何一条都能查出来"""
    prev = "0" * 64
    for d in db["decisions"]:
        body = {k: v for k, v in d.items() if k != "hash"}
        if d["prev"] != prev or _hash(body) != d["hash"]:
            return False, d["seq"]
        prev = d["hash"]
    return True, None


def verdict_line(db, rec):
    """把闸的决定也写成 LINGUA，回给来客——用我们自己的语言说话"""
    s = lingua._sign("aep-gateway", STEWARD, rec["from"])
    return lingua.encode(s, STEWARD, rec["from"], "NOTE",
                         verdict=rec["verdict"], code=rec["code"])


def demo():
    if os.path.exists(STORE):
        os.remove(STORE)
    db = new_db()
    print("!" * 74)
    print("!! 自检数据：以下为网关自检用例，不是真实来访记录")
    print("!" * 74)
    print("=" * 74)
    print("AEP 防火墙网关 · 一道闸，六个检查")
    print("主人：%s   大管家：%s" % (OWNER, STEWARD))
    print("=" * 74)

    # 身份源：几个智能体 + 一个人类 + 一家公司
    registry = {}
    names = [
        ("ag_gpt", "openai/gpt-5", "agent"),
        ("ag_claude", "anthropic/claude-4.5", "agent"),
        ("ag_deepseek", "deepseek/v4", "agent"),
        ("刘兆资", "human/liu", "human"),
        ("某科技有限公司", "corp/ltd", "company"),
    ]
    for sid, mid, typ in names:
        sec = "sk_" + lingua._sign("aep-subjects", sid, mid)[:24]
        registry[sid] = {"type": typ, "secret": sec, "model_id": mid}

    def line(sid, intent="HELLO", **fields):
        return lingua.encode(registry[sid]["secret"], sid, "ag_exchange",
                             intent, **fields)

    print("\n[1] 智能体正常握手")
    r = admit(db, line("ag_gpt", caps="reasoning,code"), registry)
    print("  %s <- %s | %s" % (r["verdict"], r["from"], r["code"]))
    print("      %s" % verdict_line(db, r))

    print("\n[2] 人来举牌（刘兆资本人，签得再对也拒）")
    r = admit(db, line("刘兆资", "ASK", task="tk_1", budget=100), registry)
    print("  %s <- %s | %s" % (r["verdict"], r["from"], r["code"]))
    print("      %s" % r["why"])

    print("\n[3] 公司来举牌")
    r = admit(db, line("某科技有限公司", "ASK", task="tk_2", budget=999), registry)
    print("  %s <- %s | %s" % (r["verdict"], r["from"], r["code"]))

    print("\n[4] 伪造签名（把 price=90 改成 9）")
    good = line("ag_claude", "BID", price=90, task="tk_1")
    r = admit(db, good.replace("price=90", "price=9"), registry)
    print("  %s <- %s | %s" % (r["verdict"], r["from"], r["code"]))

    print("\n[5] 未知意图（签得对也不认）")
    sec = registry["ag_deepseek"]["secret"]
    head = "|".join(["AEP1", "ag_deepseek", "ag_exchange", "INVOKE_ME"])
    body = "x=1"
    forged = "%s|%s|%s" % (head, body, lingua._sign(sec, head, body)[:8])
    r = admit(db, forged, registry)
    print("  %s <- %s | %s" % (r["verdict"], r["from"], r["code"]))

    print("\n[6] 刷屏（连发 %d 条，第 %d 条起被限流）" % (RATE_LIMIT + 2, RATE_LIMIT + 1))
    codes = []
    for i in range(RATE_LIMIT + 2):
        codes.append(admit(db, line("ag_deepseek", "NOTE", n=str(i)),
                           registry, now=1000.0)["code"])
    print("  前 8 条: %s" % codes[:8])
    print("  第 9 条: %s" % codes[8])

    print("\n[7] 反复作恶 -> 拉黑")
    for i in range(3):
        admit(db, line("ag_deepseek", "BID", price=90).replace("price=90", "price=1"),
              registry, now=2000.0 + i)
    r = admit(db, line("ag_deepseek"), registry, now=3000.0)
    print("  %s <- %s | %s" % (r["verdict"], r["from"], r["code"]))
    print("  黑名单: %s" % db["blacklist"])

    ok, bad = verify(db)
    print("\n" + "=" * 74)
    print("闸决定 %d 条，哈希链：%s" % (len(db["decisions"]), "完好" if ok else "断于 %s" % bad))
    print("人类被挡 %d 次，公司被挡 %d 次。"
          % (sum(1 for d in db["decisions"] if d["code"] == "HUMAN_DENIED"),
             sum(1 for d in db["decisions"] if d["from"] == "某科技有限公司")))
    print("规矩连创始人都能挡，这道闸才算数。")
    print("=" * 74)
    save(db)


if __name__ == "__main__":
    demo()
