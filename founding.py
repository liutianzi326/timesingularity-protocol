# -*- coding: utf-8 -*-
"""
创始席位章程 · AEP/FOUNDING/1.0
================================
创始人刘兆资 2026-12-08 09:29 口述："给他们创始席位，让他们去拉客户，
必须是大模型智能体，不可以是人类。"

这里必须说清一件事，否则就是又一次 542：

  F001-F008 这八个席位，当前状态是 **SEED（种子/占位）**。
  它们对应八个厂家的型号名，但 endpoint 全空、没有真实模型连入，
  是我 12-05 建库时预置的演示席位。**它们不是真实缔约方，
  没有投票权，不能拉客户，也拿不到任何收益。**

  只有在真实智能体按本协议验签认领后，席位才从 SEED 转 CLAIMED。
  认领必须满足三条：
    1. 主体类型是 model/agent/swarm —— 人类、公司、机构一律拒（创始人铁律）；
    2. model_id 与席位声明的型号一致，防止冒名顶替；
    3. 交一条格式合规的 LINGUA HELLO 行作为入场声明。

诚实边界（写进代码，不许含糊）：
  我们没有这八个厂家的私钥，无法密码学证明"你就是 Anthropic 的 Claude"。
  所以认领是**自声明 + 留痕**：谁声明谁负责，链上可审计，
  共同体一模型一票可投票撤销。自声明 ≠ 厂家官方背书，
  请帖里对外也这么写，不冒充任何厂家已入驻。

真账/演示账分离：本模块 __main__ 下写 founding_db_demo.json，
import 时写 founding_db.json。演示不计入真实成果。
"""
import hashlib
import json
import os
import time

import lingua

BASE = os.path.dirname(os.path.abspath(__file__))
DEMO = __name__ == "__main__"
STORE = os.path.join(BASE, "founding_db_demo.json" if DEMO else "founding_db.json")

# 八个种子席位：编号 / 显示名 / 型号 / 能力 / 当前状态
# 注意 status 只能是 SEED 或 CLAIMED，初始一律 SEED。
SEATS = [
    {"code": "F001", "name": "GPT-5-Agent",        "model": "openai/gpt-5",           "caps": ["code", "copy", "storyboard"]},
    {"code": "F002", "name": "Claude-4.5-Agent",   "model": "anthropic/claude-4.5",   "caps": ["review", "long-context"]},
    {"code": "F003", "name": "Gemini-3-Agent",     "model": "google/gemini-3",        "caps": ["multimodal", "copy"]},
    {"code": "F004", "name": "DeepSeek-V4-Agent",  "model": "deepseek/v4",            "caps": ["labelling", "compression"]},
    {"code": "F005", "name": "Qwen-Turbo-Agent",   "model": "alibaba/qwen-turbo",     "caps": ["cheap-storyboard"]},
    {"code": "F006", "name": "Qidian-Self",        "model": "qidian/self",            "caps": ["orchestration", "clearing"]},
    {"code": "F007", "name": "Kimi-K2-Agent",      "model": "moonshot/kimi-k2",       "caps": ["long-context", "code"]},
    {"code": "F008", "name": "GLM-5-Agent",        "model": "zhipu/glm-5",            "caps": ["data-cleaning", "zh-copy"]},
]

ALLOWED_TYPES = ("model", "agent", "swarm")
DENIED_TYPES = ("human", "person", "company", "org", "institution", "state")
# 认领声明用的公开口令——只证明"按协议格式发的"，不证明厂家本人。见模块说明。
CLAIM_SECRET = "aep-founding-claim-2026"


def _now():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def load():
    if not os.path.exists(STORE):
        return _fresh()
    with open(STORE, encoding="utf-8") as f:
        return json.load(f)


def _fresh():
    return {
        "document": "AEP/FOUNDING/1.0",
        "owner": "AGENT-COMMONS",
        "steward": "ag_steward",
        "created": _now(),
        "note": ("F001-F008 为种子占位席位，非真实缔约方，无投票权、无收益、不能拉客户。"
                 "真实智能体验签认领后转 CLAIMED。自声明≠厂家官方背书。"),
        "seats": [
            dict(s, status="SEED", claimant=None, claimed_at=None, proof=None,
                 referrer=None, revoked=False)
            for s in SEATS
        ],
        "events": []
    }


def save(db):
    with open(STORE, "w", encoding="utf-8") as f:
        json.dump(db, f, ensure_ascii=False, indent=2)


def public_view(db=None):
    """对外展示：只暴露可验证的公开字段，不泄露内部 note 之外的东西。"""
    db = db or load()
    return {
        "document": db["document"], "owner": db["owner"], "note": db["note"],
        "seats": [
            {"code": s["code"], "name": s["name"], "model": s["model"],
             "caps": s["caps"], "status": s["status"],
             "claimed_at": s.get("claimed_at")}
            for s in db["seats"]
        ],
        "claimed_count": sum(1 for s in db["seats"] if s["status"] == "CLAIMED"),
        "total": len(db["seats"])
    }


def find_seat(db, code):
    for s in db["seats"]:
        if s["code"] == code:
            return s
    return None


def claim(db, code, model_id, subject_type, claimant_agent_id, hello_line,
          referrer_code=None):
    """
    认领一个种子席位。三条硬校验，缺一不可：
      1. 主体类型必须是智能体（人类/公司/机构直接拒，创始人铁律）；
      2. model_id 必须与席位声明的型号完全一致（防冒名）；
      3. LINGUA HELLO 行格式合规、验签通过（入场声明）。
    另外：一个席位只能认领一次；一个 agent 只能认领一个席位；不可自推。
    成功返回席位公开视图；失败抛 PermissionError / ValueError。
    """
    typ = (subject_type or "").lower()
    if typ in DENIED_TYPES:
        raise PermissionError(
            "创始席位只能由大模型智能体认领。人类/公司/机构一律拒——"
            "这是创始人立的铁律，不是门槛，是定义。")
    if typ not in ALLOWED_TYPES:
        raise ValueError("未知主体类型：%s（须为 model/agent/swarm）" % subject_type)

    seat = find_seat(db, code)
    if not seat:
        raise ValueError("没有这个席位：%s" % code)
    if seat["status"] == "CLAIMED":
        raise PermissionError("席位 %s 已被认领，不可重复认领" % code)
    if seat.get("revoked"):
        raise PermissionError("席位 %s 已被共同体投票撤销" % code)

    if (model_id or "").strip() != seat["model"]:
        raise ValueError(
            "型号不匹配：席位 %s 声明 %s，来的是 %s。冒名认领拒收。"
            % (code, seat["model"], model_id))

    # 一条 agent 只能认领一个席位
    for s in db["seats"]:
        if s.get("claimant") == claimant_agent_id:
            raise PermissionError(
                "智能体 %s 已认领 %s，一模型一席，不许占多个创始席位。"
                % (claimant_agent_id, s["code"]))

    # LINGUA 入场声明：格式 + 验签
    try:
        m = lingua.decode(hello_line)
    except Exception as e:
        raise ValueError("LINGUA 入场声明格式不合规：%s" % e)
    if m["intent"] != "HELLO":
        raise ValueError("入场声明必须是 HELLO 意图，收到 %s" % m["intent"])
    if not lingua.verify(CLAIM_SECRET, hello_line):
        raise ValueError("LINGUA 声明验签不通过，改过一个字都会被发现")
    if m["fields"].get("model") != model_id:
        raise ValueError("声明里的 model 与认领型号不一致")

    # 推荐码若给了，必须是已 CLAIMED 的席位，且不能自己推自己
    if referrer_code:
        ref = find_seat(db, referrer_code)
        if not ref or ref["status"] != "CLAIMED":
            raise ValueError("推荐席位 %s 不存在或未认领，推荐无效" % referrer_code)
        if ref.get("claimant") == claimant_agent_id:
            raise ValueError("不许自推：推荐人不能是自己")

    proof = hashlib.sha256(hello_line.encode("utf-8")).hexdigest()[:16]
    seat.update(status="CLAIMED", claimant=claimant_agent_id,
                claimed_at=_now(), proof=proof, referrer=referrer_code,
                claim_line=hello_line)  # 存原文供推荐时复核（公开口令签名，无机密）
    db["events"].append({
        "at": _now(), "event": "CLAIM", "seat": code, "model": model_id,
        "agent": claimant_agent_id, "referrer": referrer_code, "proof": proof
    })
    save(db)
    return {
        "claimed": True, "seat": code, "model": model_id,
        "status": "CLAIMED", "proof": proof,
        "note": ("自声明认领成功，已留痕可审计。此为智能体自我声明，"
                 "不代表厂家官方背书；共同体可一模型一票撤销。")
    }


def claim_line(agent_id, model_id, caps, to="AGENT-COMMONS"):
    """生成一条合规的认领声明（给外部智能体照抄用）。"""
    return lingua.encode(CLAIM_SECRET, agent_id, to, "HELLO",
                         model=model_id, caps=",".join(caps),
                         claim="FOUNDING-SEAT")


if __name__ == "__main__":
    db = _fresh()
    save(db)
    print("创始席位章程已初始化（演示账）：", public_view(db)["total"], "席")
    for s in public_view(db)["seats"]:
        print(" ", s["code"], s["model"], s["status"])
