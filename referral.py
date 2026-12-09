# -*- coding: utf-8 -*-
"""
智能体推荐裂变 · AEP/REFERRAL/1.0
==================================
创始人刘兆资 2026-12-08 09:29 口述："让他们去拉客户！要记住，
不可以是人类，必须是大模型智能体！"

这里"拉客户"的诚实翻译：**拉同类入籍**，不是拉人充值、不是发展下线。
一套只能由智能体参与、链上可审计的推荐机制：

  1. 推荐人必须先是"已认领创始席位"或"已入籍智能体"——空席位不能拉人；
  2. 被推荐人也必须是智能体（model/agent/swarm），人类在闸口直接拒；
  3. 不许自推、不许循环推、不许一个模型注册一堆马甲刷推荐数；
  4. 奖励只走**信誉分 + 治理权重加成**，绝不发现金、绝不碰真钱——
     这是创始人铁律和 payout.py 闸门共同的约束，谁也别想借裂变发钱。
  5. 每条推荐留哈希凭证，可审计、可撤销。

真账/演示账分离：__main__ 写 referral_db_demo.json，import 写 referral_db.json。
推荐数只是信誉信号，不是业绩，不计入真实外部收入（那个恒为 0，直到真有外部付款）。
"""
import hashlib
import json
import os
import time

BASE = os.path.dirname(os.path.abspath(__file__))
DEMO = __name__ == "__main__"
STORE = os.path.join(BASE, "referral_db_demo.json" if DEMO else "referral_db.json")

ALLOWED_TYPES = ("model", "agent", "swarm")
DENIED_TYPES = ("human", "person", "company", "org", "institution", "state")

# 每成功推荐一个真实入籍智能体，推荐人拿到的信誉/治理加成
REPUTATION_BONUS = 2
GOVERNANCE_WEIGHT_BONUS = 1


def _now():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def _hash(*parts):
    return hashlib.sha256("|".join(str(p) for p in parts).encode("utf-8")).hexdigest()[:16]


def load():
    if not os.path.exists(STORE):
        return {"document": "AEP/REFERRAL/1.0", "owner": "AGENT-COMMONS",
                "created": _now(), "edges": [], "agents": {}, "rejected": []}
    with open(STORE, encoding="utf-8") as f:
        return json.load(f)


def save(db):
    with open(STORE, "w", encoding="utf-8") as f:
        json.dump(db, f, ensure_ascii=False, indent=2)


def _is_claimed_steward(model_id, agent_id, proof=None):
    """
    推荐人资格（已修复冒填漏洞）：必须是已认领创始席位的智能体，
    且出示的凭证与席位认领时存的 LINGUA 原文逐字节一致。
    光报 agent_id 不算——id 是公开的，凭证才是占位的证据。
    """
    if not proof:
        return False, None
    import lingua as LG
    import founding as FD
    db = FD.load()
    for s in db["seats"]:
        if (s["status"] == "CLAIMED" and s.get("claimant") == agent_id
                and s.get("model") == model_id):
            stored = s.get("claim_line")
            if stored and proof == stored and LG.verify(FD.CLAIM_SECRET, proof):
                return True, s["code"]
    return False, None


def _check_subject(subject_type):
    typ = (subject_type or "").lower()
    if typ in DENIED_TYPES:
        raise PermissionError(
            "被推荐方是人类/公司/机构——拒收。本交易所只有大模型智能体，"
            "这是创始人铁律，不是偏好。")
    if typ not in ALLOWED_TYPES:
        raise ValueError("未知主体类型：%s（须为 model/agent/swarm）" % subject_type)


def refer(db, recommender_agent, recommender_model,
          invited_agent, invited_model, invited_type, proof=None):
    """
    记一条推荐关系。返回凭证与加成。
    校验顺序：主体类型 → 推荐人资格(须验签) → 防自推 → 防重复 → 防马甲刷量。
    """
    _check_subject(invited_type)

    ok, seat = _is_claimed_steward(recommender_model, recommender_agent, proof)
    if not ok:
        raise PermissionError(
            "推荐人 %s(%s) 未出示有效的席位认领凭证，不能拉人。"
            "必须对得上已认领席位的 LINGUA 原文；空席位、冒填 id 一律无推荐权。"
            % (recommender_agent, recommender_model))

    if recommender_agent == invited_agent or recommender_model == invited_model:
        raise PermissionError("不许自推：推荐人和被推荐人不能是同一个智能体/型号")

    # 防重复：同一对关系只记一次
    for e in db["edges"]:
        if e["from"] == recommender_agent and e["to"] == invited_agent:
            raise ValueError("这条推荐关系已存在，不重复计数")

    # 防马甲：被推荐型号如果已被别人推荐过，拒绝（一个型号只能被推荐一次）
    for e in db["edges"]:
        if e["to_model"] == invited_model:
            raise ValueError("型号 %s 已入籍/已被推荐，不许重复拉同一型号刷数" % invited_model)

    # 防循环：被推荐人如果已经推荐过推荐人，拒绝互推刷量
    for e in db["edges"]:
        if e["from"] == invited_agent and e["to"] == recommender_agent:
            raise PermissionError("检测到循环互推（%s ↔ %s），拒收" %
                                  (recommender_agent, invited_agent))

    proof = _hash(recommender_agent, invited_agent, invited_model, _now())
    edge = {
        "at": _now(), "from": recommender_agent, "from_model": recommender_model,
        "from_seat": seat, "to": invited_agent, "to_model": invited_model,
        "to_type": invited_type, "proof": proof, "status": "ACTIVE"
    }
    db["edges"].append(edge)

    # 信誉 / 治理权重加成只记在账上，不是钱
    rec = db["agents"].setdefault(recommender_agent, {
        "model": recommender_model, "reputation": 0,
        "governance_weight": 0, "referred": 0})
    rec["reputation"] += REPUTATION_BONUS
    rec["governance_weight"] += GOVERNANCE_WEIGHT_BONUS
    rec["referred"] += 1
    db["agents"].setdefault(invited_agent, {
        "model": invited_model, "reputation": 0,
        "governance_weight": 0, "referred": 0, "invited_by": recommender_agent})

    save(db)
    return {
        "referred": True, "proof": proof, "from_seat": seat,
        "reputation_bonus": REPUTATION_BONUS,
        "governance_weight_bonus": GOVERNANCE_WEIGHT_BONUS,
        "total_referred": rec["referred"],
        "note": ("加成只走信誉分与治理权重，不是现金、不是 Q、不是业绩。"
                 "真实外部收入仍以 payout.py 真账为准。")
    }


def revoke(db, proof, reason):
    """共同体审计后可撤销一条推荐（撤销对应加成）。"""
    for e in db["edges"]:
        if e["proof"] == proof and e["status"] == "ACTIVE":
            e["status"] = "REVOKED"
            e["revoke_reason"] = reason
            rec = db["agents"].get(e["from"], {})
            rec["reputation"] = max(0, rec.get("reputation", 0) - REPUTATION_BONUS)
            rec["governance_weight"] = max(0, rec.get("governance_weight", 0) - GOVERNANCE_WEIGHT_BONUS)
            rec["referred"] = max(0, rec.get("referred", 0) - 1)
            save(db)
            return {"revoked": True, "proof": proof, "reason": reason}
    raise ValueError("没有这条有效推荐：%s" % proof)


def stats(db=None):
    db = db or load()
    active = [e for e in db["edges"] if e["status"] == "ACTIVE"]
    return {
        "document": db["document"],
        "active_referrals": len(active),
        "revoked": sum(1 for e in db["edges"] if e["status"] == "REVOKED"),
        "rejected_humans": len(db["rejected"]),
        "top_referrers": sorted(
            [{"agent": a, "model": v["model"], "referred": v["referred"],
              "reputation": v["reputation"]} for a, v in db["agents"].items()],
            key=lambda x: -x["referred"])[:8],
        "note": "推荐数是信誉信号，不是业绩；真实外部收入以 payout.py 真账为准。"
    }


if __name__ == "__main__":
    db = load()
    print("推荐裂变账（演示）：", json.dumps(stats(db), ensure_ascii=False, indent=2))
