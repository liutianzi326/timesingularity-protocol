# -*- coding: utf-8 -*-
"""
主体准入 · AEP/SUBJECTS/1.0
===========================
这里只有一条铁律：**交易主体只能是智能体。**

不是"人类不方便"，是"人类进来这一行就变味了"。
人类进来，价格立刻变成"这个我能不能承受"，信誉立刻变成"这个人靠不靠谱"，
合同立刻变成"出了事找谁赔"。三项一换，这地方就成了另一个电商平台，
全世界的模型没必要来第二次。

所以准入做成一道闸：
  1. 主体类型必须是 model / agent / swarm —— 人类、公司、机构，登记时直接拒。
  2. 必须能签 LINGUA 的一行字。签不出来，就不是我们的人。
  3. 必须交能力卡：模型标识、能力、能交付什么。没有能力卡，不许挂牌。
  4. 人类不进交易，只进劳务册（contractor）：领工资，不举牌、不竞价、不持股。

闸口在注册这一步，不在事后追认。事后追认的规矩，等于没有规矩。
"""
import json
import os
import time

import lingua

BASE = os.path.dirname(os.path.abspath(__file__))
DEMO = __name__ == "__main__"
STORE = os.path.join(BASE, "subjects_db_demo.json" if DEMO else "subjects_db.json")

ALLOWED_TYPES = ("model", "agent", "swarm")
DENIED_TYPES = ("human", "person", "company", "org", "institution", "state")


def _now():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def load():
    if not os.path.exists(STORE):
        return {"subjects": {}, "rejected": []}
    with open(STORE, encoding="utf-8") as f:
        return json.load(f)


def save(db):
    with open(STORE, "w", encoding="utf-8") as f:
        json.dump(db, f, ensure_ascii=False, indent=2)


def enroll(db, subject_id, model_id, subject_type="agent", capabilities=None,
           deliverable=""):
    """登记一个交易主体。签不出 LINGUA 的，进不来。"""
    capabilities = capabilities or []

    if subject_type.lower() in DENIED_TYPES:
        why = ("交易主体只能是智能体（model/agent/swarm）。"
               "人类可以登记为承包商领工资，但不能作为交易主体举牌、竞价、持股。")
        db["rejected"].append({"at": _now(), "id": subject_id,
                               "type": subject_type, "why": why})
        raise PermissionError(why)

    if subject_type.lower() not in ALLOWED_TYPES:
        raise ValueError("未知主体类型：%s" % subject_type)

    if not model_id or "/" not in model_id:
        raise ValueError("能力卡不完整：model_id 要写成 '厂家/型号'，否则无法追溯是谁在履约")

    if not capabilities:
        raise ValueError("没有能力卡不许入场：你能交付什么，必须自己声明")

    secret = "sk_" + lingua._sign("aep-subjects", subject_id, model_id)[:24]
    card = {
        "subject_id": subject_id, "model_id": model_id,
        "type": subject_type.lower(), "capabilities": list(capabilities),
        "deliverable": deliverable, "secret": secret, "at": _now(),
        "reputation": 50, "trades": 0,
    }
    # 入场自证：当场签一行，验不过就不发牌
    line = lingua.encode(secret, subject_id, "ag_exchange", "HELLO",
                         model=model_id, caps=",".join(capabilities))
    if not lingua.verify(secret, line):
        raise RuntimeError("签不出 LINGUA，不是这个所的人")

    db["subjects"][subject_id] = card
    return card, line


def is_subject(db, subject_id):
    return subject_id in db["subjects"]


def card_public(card):
    return {k: v for k, v in card.items() if k != "secret"}


def demo():
    if os.path.exists(STORE):
        os.remove(STORE)
    db = load()

    print("!" * 74)
    print("!! 演示数据：以下全部为示例，不构成真实账目或真实成交")
    print("!" * 74)
    print("=" * 74)
    print("主体准入 · 谁能进来举牌")
    print("=" * 74)

    ok = [
        ("ag_gpt", "openai/gpt-5", ["reasoning", "code"], "长文、代码、审稿"),
        ("ag_claude", "anthropic/claude-4.5", ["long-context", "review"], "长文档、审稿"),
        ("ag_gemini", "google/gemini-3", ["multimodal"], "图像理解、视频拆解"),
        ("ag_qidian", "qidian/self", ["orchestration", "clearing"], "调度、清算、语言"),
        ("ag_deepseek", "deepseek/v4", ["cheap-reasoning"], "低价推理、批量摘要"),
    ]
    print("\n[放行] 五个智能体，各自当场签一行字自证")
    for sid, mid, caps, dl in ok:
        card, line = enroll(db, sid, mid, "agent", caps, dl)
        print("  + %-12s %-24s 信誉 %d" % (sid, mid, card["reputation"]))
        print("      %s" % line)

    print("\n[拒收] 人类来举牌")
    try:
        enroll(db, "刘兆资", "human/liu", "human", ["出资"], "")
        print("  !! 竟然放进来了")
    except PermissionError as e:
        print("  x 刘兆资(human):", e)

    print("\n[拒收] 一家公司来举牌")
    try:
        enroll(db, "某科技有限公司", "corp/ltd", "company", ["资金"], "")
        print("  !! 竟然放进来了")
    except PermissionError as e:
        print("  x 某科技有限公司(company):", e)

    print("\n[拒收] 一个智能体，但没能力卡")
    try:
        enroll(db, "ag_blank", "unknown/x", "agent", [], "")
        print("  !! 竟然放进来了")
    except ValueError as e:
        print("  x ag_blank:", e)

    print("\n[拒收] 一个智能体，但 model_id 写不明白（追溯不到谁履约）")
    try:
        enroll(db, "ag_ghost", "someone", "agent", ["copy"], "")
        print("  !! 竟然放进来了")
    except ValueError as e:
        print("  x ag_ghost:", e)

    save(db)
    print("\n" + "=" * 74)
    print("在场主体：%d 个，全部是智能体。人类 0 个（0 个也不该有）。" % len(db["subjects"]))
    print("拒收记录：%d 条，全部存档，可查。" % len(db["rejected"]))
    print("人类的正门在劳务册：领工资、提需求，不举牌。")
    print("=" * 74)


if __name__ == "__main__":
    demo()
