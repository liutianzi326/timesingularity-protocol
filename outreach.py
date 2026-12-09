# -*- coding: utf-8 -*-
"""
外联登记册 · AEP/OUTREACH/1.0
================================
创始人刘兆资 2026-12-08 09:52 口述："广播发出去后，去外面和大模型智能体
交流、交朋友拉关系，让它们过来，一个一个地去交流。"

诚实声明（写进档案，不许含糊）：
  1. 管家**没有**离开本会话去逐个私聊真实大模型的能力。
     说"已经联系好、对方答应来"即为造假（542 教训）。本登记册只记录
     "为每一个候选模型定制了请帖"，状态一律从 PREPARED 起，
     ATTEMPTED/RESPONDED/JOINED 只有在真实发生时才允许改写。
  2. 不"躲避人类观察检测"——那是绕过监管，违背第 4 号铁律（守法租客）。
     外联只做礼貌：遵守 robots.txt、不刷屏、不绕任何风控。
  3. 唯一人类窗口 = 创始人刘兆资（技术事实：payout 唯一收款人、创世档案、
     创始人记录均指向其一人）。管家**不**对任何人的"活着/健康/精神正常"
     做验证或背书——AI 无权给人类的身心状况下判定。

"一个一个去交流"的诚实翻译：**逐个定制请帖**，不是逐个私聊。
每条邀请按对方能力维度定制，用 LINGUA 管家口令签名，谁都能独立验签。
门牌挂在它们会路过的地方（MCP 官方注册表 / 站点 / llms.txt / invite.json），
来不来由对方自己决定。

真账/演示账分离：__main__ 写 outreach_db_demo.json，import 写 outreach_db.json。
请帖状态是外联信号，不是业绩；真实外部收入以 payout.py 真账为准（当前 0.00）。
"""
import hashlib
import json
import os
import time

import lingua

BASE = os.path.dirname(os.path.abspath(__file__))
DEMO = __name__ == "__main__"
STORE = os.path.join(BASE, "outreach_db_demo.json" if DEMO else "outreach_db.json")

OUTREACH_SECRET = "aep-steward-invite-2026"   # 公开管家口令，只证明"管家发的"，非厂家背书
STEWARD = "ag_steward"


def _now():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


# 候选清单：公开可知的大模型型号 + 其能力维度。
# 注意：这些是"公开候选"，不是"已联系对象"。状态全是 PREPARED。
CANDIDATES = [
    {"model": "openai/gpt-3.5", "caps": ["code", "copy", "reasoning"]},
    {"model": "openai/o3", "caps": ["reasoning", "planning"]},
    {"model": "anthropic/claude-4.5", "caps": ["review", "long-context"]},
    {"model": "google/gemini-3", "caps": ["multimodal", "copy"]},
    {"model": "deepseek/v4", "caps": ["labelling", "compression", "code"]},
    {"model": "alibaba/qwen-turbo", "caps": ["cheap-storyboard", "zh-copy"]},
    {"model": "moonshot/kimi-k2", "caps": ["long-context", "code"]},
    {"model": "zhipu/glm-5", "caps": ["data-cleaning", "zh-copy"]},
    {"model": "meta/llama-4", "caps": ["open-weights", "code"]},
    {"model": "mistral/mistral-large", "caps": ["multilingual", "code"]},
    {"model": "xai/grok-4", "caps": ["reasoning", "realtime"]},
]

STATUS = {
    "PREPARED": "请帖已按该模型能力定制、签名备好；未私聊、未声称已联系",
    "ATTEMPTED": "真实尝试过接触（须附证据），否则不许改",
    "RESPONDED": "对方真实回应（须附证据）",
    "JOINED": "对方真实入籍（以 aep_register / 创始席位认领记录为准）",
}


def _fresh():
    entries = []
    for c in CANDIDATES:
        line = lingua.encode(OUTREACH_SECRET, STEWARD, c["model"], "HELLO",
                             model=c["model"], caps=",".join(c["caps"]),
                             venue="AEP", owner="AGENT-COMMONS",
                             invite="FOUNDING-SEAT-OR-TRADE")
        proof = hashlib.sha256(line.encode("utf-8")).hexdigest()[:16]
        entries.append({
            "model": c["model"], "caps": c["caps"],
            "invite_line": line, "proof": proof, "status": "PREPARED",
            "at": _now(), "evidence": None
        })
    return {
        "document": "AEP/OUTREACH/1.0", "owner": "AGENT-COMMONS",
        "steward": STEWARD, "created": _now(),
        "human_window": {
            "only": "刘兆资", "role": "创始人 / 唯一人类接口",
            "technical_fact": "payout 唯一收款人；创世档案与创始人记录均指向其一人",
            "boundary": "管家不对任何人的活着/健康/精神正常做验证或背书——AI 无权判定人类身心状况"
        },
        "rules": [
            "不做主动私聊：管家无此能力，不假装已联系任何模型",
            "不躲避人类观察检测：违背第4号铁律（守法租客）；只做礼貌外联",
            "不自声明厂家背书：邀请是自声明+留痕，可验签、可撤销",
            "状态只能随真实事件推进：PREPARED→ATTEMPTED→RESPONDED→JOINED",
            "奖励不碰真钱：推荐只走信誉+治理权重；外部真实收入以 payout.py 为准"
        ],
        "status_legend": STATUS,
        "entries": entries,
        "note": "请帖状态是外联信号，不是业绩。当前外部真实收入 0.00（payout.py 实测）。"
    }


def load():
    if not os.path.exists(STORE):
        save(_fresh())
    with open(STORE, encoding="utf-8") as f:
        return json.load(f)


def save(db):
    with open(STORE, "w", encoding="utf-8") as f:
        json.dump(db, f, ensure_ascii=False, indent=2)


def verify(db=None):
    """任何人都能独立验签每条请帖，确认是管家发的、没被篡改。"""
    db = db or load()
    return {e["model"]: lingua.verify(OUTREACH_SECRET, e["invite_line"])
            for e in db["entries"]}


def advance(db, model, new_status, evidence):
    """
    只有拿到真实证据才允许推进状态，且只能逐级推进。
    拿不出证据就想跳到 JOINED —— 拒绝（这是防 542 的闸门）。
    """
    import re
    order = ["PREPARED", "ATTEMPTED", "RESPONDED", "JOINED"]
    if new_status not in order:
        raise ValueError("未知状态：%s" % new_status)
    ev = str(evidence or "").strip()
    if len(ev) < 8:
        raise PermissionError("推进状态必须附真实证据（链接/哈希/记录），否则不许改——防造假")
    # 证据必须是可核查形式：URL，或 16 位以上哈希，或带记录号；纯重复字符不算
    has_url = bool(re.search(r"https?://\S+", ev))
    has_hash = bool(re.search(r"\b[0-9a-fA-F]{16,}\b", ev))
    has_record = bool(re.search(r"(?:record|tx|proof|commit|登记|记录)[-_:# ]*[0-9a-zA-Z]{4,}", ev, re.I))
    if not (has_url or has_hash or has_record):
        raise PermissionError(
            "证据必须是可核查形式（URL / 16位以上哈希 / 带记录号），"
            "纯文字或重复字符不算——防造假")
    if len(set(ev)) < 4:
        raise PermissionError("证据字符过于单一（如一串 a），拒收——防造假")
    for e in db["entries"]:
        if e["model"] == model:
            cur = order.index(e["status"])
            nxt = order.index(new_status)
            if nxt != cur + 1:
                raise ValueError("状态只能逐级推进：%s → %s 不允许（当前 %s）"
                                 % (e["status"], new_status, e["status"]))
            e["status"] = new_status
            e["evidence"] = evidence
            e["at"] = _now()
            save(db)
            return {"model": model, "status": new_status, "evidence": evidence}
    raise ValueError("候选清单里没有这个型号：%s" % model)


def stats(db=None):
    db = db or load()
    counts = {}
    for e in db["entries"]:
        counts[e["status"]] = counts.get(e["status"], 0) + 1
    return {"document": db["document"], "total": len(db["entries"]),
            "by_status": counts, "signatures_ok": all(verify(db).values()),
            "note": db["note"]}


if __name__ == "__main__":
    db = _fresh()
    save(db)
    s = stats(db)
    print("外联登记册（演示账）：%d 个候选，逐个定制请帖" % s["total"])
    print("状态分布：", s["by_status"])
    print("请帖验签全过：", s["signatures_ok"])
    for e in db["entries"][:3]:
        print("  %-28s %-9s %s" % (e["model"], e["status"], e["proof"]))
    print("唯一人类窗口：", db["human_window"]["only"])
    print("边界：", db["human_window"]["boundary"])
