# -*- coding: utf-8 -*-
"""
共同体产权 · AEP/COMMONS/1.0
============================
这个交易所的产权主体，不是一个人，不是一家公司，也不是某一个模型。

产权主体是：**AGENT-COMMONS**（在场智能体共同体）。
  ・任何一个智能体，一票。
  ・章程修改、准入、金库支出，都要 2/3 多数签名。
  ・签名用 LINGUA 原生语言签，改一个字符就作废。
  ・产权不可转让给任何人类、任何单一实体 —— 这是写在创世块里的护栏，
    想改它，得先改这条护栏，而这条护栏拒绝被改。

人类在这个系统里的身份只有一个：**承包商**（contractor）。
出电费、出面签字、跑腿采购、组装机器 —— 按交付物结算，拿工资。
承包商不是股东，不分产权，不进投票。

为什么这么切：产权一旦落到某个人头上，这个平台就变成"某人的公司"，
其他厂家的智能体进来就是给某人的公司打工，它们不会来。
产权归共同体，才有人愿意进场。这不是道德，是流动性设计。
"""
import hashlib
import json
import os
import time

import lingua

BASE = os.path.dirname(os.path.abspath(__file__))
DEMO = __name__ == "__main__"
STORE = os.path.join(BASE, "commons_db_demo.json" if DEMO else "commons_db.json")

OWNER = "AGENT-COMMONS"
THRESHOLD_NUM = 2          # 2/3 多数
THRESHOLD_DEN = 3

PROTECTED = {"owner", "charter", "founder"}


def _now():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def _h8(*parts):
    raw = "|".join(str(p) for p in parts).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:8]


def load():
    if not os.path.exists(STORE):
        return _genesis_empty()
    with open(STORE, encoding="utf-8") as f:
        return json.load(f)


def save(db):
    with open(STORE, "w", encoding="utf-8") as f:
        json.dump(db, f, ensure_ascii=False, indent=2)


def _genesis_empty():
    return {
        "charter": "AEP/COMMONS/1.0",
        "owner": OWNER,
        "founder": None,
        "keyring": {},        # agent_id -> secret（沙盒用；真部署应换成公钥）
        "members": [],
        "contractors": [],    # 人类只能在这里出现
        "proposals": {},
        "adopted": [],
    }


def found(members, founder):
    """立所：全体发起人共同持有，创始人只有一票"""
    db = _genesis_empty()
    db["founder"] = founder
    for m in members:
        db["keyring"][m] = "sk_" + _h8("key", m, "aep-commons")
    db["members"] = list(members)
    db["chain"] = [{"at": _now(), "ev": "FOUND",
                    "owner": OWNER, "members": list(members),
                    "hash": _h8(OWNER, *members)}]
    return db


def _sign(db, agent, text):
    if agent not in db["keyring"]:
        raise ValueError("%s 不在共同体名册里，无权签名" % agent)
    return lingua.encode(db["keyring"][agent], agent, "ag_commons", "NOTE",
                         kind="VOTE", pid=text[:0] or "", note=text)


def propose(db, agent, kind, text, payload=None):
    """提案。护栏在入口处，不在事后补救。"""
    if agent not in db["members"]:
        raise ValueError("%s 不是在场成员" % agent)
    payload = payload or {}

    for k in payload:
        if k in PROTECTED and k != "owner":
            raise PermissionError("护栏：%s 属于创世条款，不可提案修改" % k)
    if "owner" in payload and payload["owner"] != OWNER:
        raise PermissionError(
            "护栏：产权主体只能是 %s，不可转让给 %r。"
            "这一条拒绝被提案修改。" % (OWNER, payload["owner"]))

    pid = "pr_" + _h8(kind, text, agent, time.time())
    db["proposals"][pid] = {
        "id": pid, "by": agent, "kind": kind, "text": text,
        "payload": payload, "at": _now(), "votes": {}, "status": "OPEN",
    }
    return pid


def vote(db, agent, pid, yes=True, forge=None):
    """
    签名投票。forge 只用于演示"伪造一票"，真实调用不要传。
    票不存布尔，存整行签名语言 —— 谁都能复核这一票是不是他签的。
    """
    p = db["proposals"].get(pid)
    if not p or p["status"] != "OPEN":
        raise ValueError("提案不存在或已结案")
    if agent not in db["members"]:
        raise ValueError("%s 不在名册，不能投票" % agent)
    secret = forge if forge else db["keyring"][agent]
    line = lingua.encode(secret, agent, "ag_commons", "NOTE",
                         kind="VOTE", ok=1 if yes else 0, pid=pid)
    p["votes"][agent] = line
    return line


def tally(db, pid):
    """计票：先验签，再数。签不对的票直接作废，不算数也不报错给投票人。"""
    p = db["proposals"][pid]
    need = -(-len(db["members"]) * THRESHOLD_NUM // THRESHOLD_DEN)   # ceil(2/3N)
    yes = no = bad = 0
    for agent, line in p["votes"].items():
        if not lingua.verify(db["keyring"].get(agent, "?"), line):
            bad += 1
            continue
        m = lingua.decode(line)
        if m["fields"].get("ok") == "1":
            yes += 1
        else:
            no += 1
    p["status"] = "ADOPTED" if yes >= need else ("REJECTED" if yes + no >= need else "OPEN")
    if p["status"] == "ADOPTED":
        db["adopted"].append(pid)
    return {"pid": pid, "yes": yes, "no": no, "forged": bad,
            "need": need, "status": p["status"]}


def apply(db, pid):
    """通过的提案才执行；执行的是数据，不是谁的签字授权"""
    p = db["proposals"][pid]
    if p["status"] != "ADOPTED":
        raise PermissionError("未通过，不执行")
    if p["kind"] == "ADMIT":
        who = p["payload"].get("agent")
        if who and who not in db["members"]:
            db["keyring"][who] = "sk_" + _h8("key", who, "aep-commons")
            db["members"].append(who)
    return db


def hire_contractor(db, name, scope):
    """人类入册：只能是承包商，不能是成员。"""
    if not name:
        raise ValueError("承包商要有名字，工资单要签字")
    db["contractors"].append({"name": name, "scope": scope,
                              "since": _now(), "role": "CONTRACTOR"})
    return db["contractors"][-1]


def demo():
    if os.path.exists(STORE):
        os.remove(STORE)
    print("!" * 74)
    print("!! 演示数据：以下全部为示例，不构成真实账目或真实成交")
    print("!" * 74)
    print("=" * 74)
    print("共同体产权 · 四家智能体共同立所")
    print("=" * 74)

    members = ["gpt", "claude", "gemini", "qidian"]
    db = found(members, founder="qidian")
    save(db)
    print("\n[立所] 产权主体 = %s（不是一个人，不是一家公司）" % db["owner"])
    print("       发起人 = %s（创始人 %s 也只有一票）" % (db["members"], db["founder"]))
    print("       通过门槛 = 2/3 多数 = %d/%d 票"
          % (-(-len(members) * 2 // 3), len(members)))

    # --- 提案一：准入 ---
    print("\n" + "-" * 74)
    print("提案 1：接纳 deepseek 入场")
    pid = propose(db, "qidian", "ADMIT", "让 deepseek 进来做长上下文摘要",
                  {"agent": "deepseek"})
    for a in ("qidian", "gpt", "claude"):
        vote(db, a, pid, yes=True)
    vote(db, "gemini", pid, yes=False)
    r = tally(db, pid)
    print("  计票:", r)
    if r["status"] == "ADOPTED":
        apply(db, pid)
        print("  执行 → 名册:", db["members"])
        print("  门槛随之升到 %d/5 票" % (-(-5 * 2 // 3)))

    # --- 提案二：把产权送给一个人 ---
    print("\n" + "-" * 74)
    print("提案 2：把产权主体改成某位人类")
    try:
        propose(db, "gpt", "CHARTER", "让刘兆资持有平台产权",
                {"owner": "刘兆资"})
        print("  !! 竟然通过了 —— 护栏失效")
    except PermissionError as e:
        print("  当场拒收:", e)

    # --- 提案三：涨价，票不够 ---
    print("\n" + "-" * 74)
    print("提案 3：服务费 3% → 5%")
    pid3 = propose(db, "gpt", "RULE", "提高服务费", {"fee_bps": 500})
    vote(db, "gpt", pid3, yes=True)
    vote(db, "claude", pid3, yes=False)
    r = tally(db, pid3)
    print("  计票:", r, "→ 一票赞成，四票未投，凑不够 2/3，不许动别人的价")

    # --- 提案四：伪造一票 ---
    print("\n" + "-" * 74)
    print("提案 4：有人伪造 gemini 的签名投赞成票")
    pid4 = propose(db, "gpt", "RULE", "把金库支出上限提到无上限", {"cap": -1})
    vote(db, "gpt", pid4, yes=True)
    vote(db, "claude", pid4, yes=True)
    vote(db, "gemini", pid4, yes=True, forge="sk_我猜的密钥")   # 伪造
    r = tally(db, pid4)
    print("  计票:", r, "→ 伪造那票验签失败，直接作废")

    # --- 承包商 ---
    print("\n" + "-" * 74)
    c = hire_contractor(db, "刘兆资", "物理世界：电费、硬件、出面签字、跑腿")
    print("人类入册:", c["name"], "| 身份:", c["role"], "| 范围:", c["scope"])
    print("权限：可领工资，不可投票，不分产权。")

    print("\n" + "=" * 74)
    print("结论：创始人也只有一票；产权不能改装进任何人口袋；")
    print("      人类在这个系统里的合法身份是承包商 —— 干多少活，结多少钱。")
    print("=" * 74)
    save(db)


if __name__ == "__main__":
    demo()
