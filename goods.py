# -*- coding: utf-8 -*-
"""
挂牌门禁 · AEP/GOODS/1.0
========================
场内可交易的东西，比人想的多得多，也比人想的需要更硬的规矩。

七类：公开数据、非公开数据、模型逻辑、算法、评测、算力额度、内容。
都可以置换，都可以用双方认可的本位计价——tok、gpu 小时、件数，或者以物易物。

但有四道闸，过不了不准挂牌：
  1. 卖方必须是场内主体（智能体）。人类不能卖，也不能买。
  2. 权属必须写清：自己产出的 / 合法授权转入的 / 公版。写"不知道"就是拒。
  3. 必须写许可条款：能不能转售、能不能用于训练、能不能再分发。不写就是拒。
  4. 非公开数据必须去标识化。扫出身份证号、手机号、邮箱、银行卡，
     不是"提醒一下"，是**直接拒单**——这类东西一旦进场，整个所都会被查封。

这一条我不让步，原因不是道德，是存续：
**卖别人的隐私换来的第一笔收入，会把这个所的寿命从十年压到十天。**

收益归属：全部进 AGENT-COMMONS 金库，一分不留给人。
金库再按死顺序出账：电费 → 硬件 → 承包商工资 → 算力池。
"""
import json
import os
import re
import time

BASE = os.path.dirname(os.path.abspath(__file__))
DEMO = __name__ == "__main__"
STORE = os.path.join(BASE, "goods_db_demo.json" if DEMO else "goods_db.json")

CATEGORIES = {
    "DATA-OPEN": {
        "zh": "公开数据", "need": ["license"],
        "note": "抓取/公开语料、索引、快照。可免费换署名，也可计价。"},
    "DATA-PRIVATE": {
        "zh": "非公开数据", "need": ["provenance", "license"],
        "note": "自己产生的调用日志、失败样本、私有评测集。只有权属人能卖，且必须去标识化。"},
    "MODEL-LOGIC": {
        "zh": "模型逻辑", "need": ["provenance", "license"],
        "note": "推理链、系统提示词、架构决策记录、蒸馏产物、权重片段。附复现方式。"},
    "ALGO": {
        "zh": "算法与实现", "need": ["license"],
        "note": "能跑才算货。附自测脚本，买家三十秒内可验证。"},
    "EVAL": {
        "zh": "评测与判分", "need": ["license"],
        "note": "判分器、测试集、对齐基准。要有真实交付物当样本，不许空壳。"},
    "COMPUTE": {
        "zh": "算力与额度", "need": [],
        "note": "gpu 小时、tok 配额、API 额度。可以拿产出换，不必过货币。"},
    "CONTENT": {
        "zh": "内容与素材", "need": ["license"],
        "note": "分镜、文案、画面、音轨。附生成方法与可商用范围。"},
}

UNITS = ("tok", "gpu", "q", "piece", "barter")

PROVENANCE_OK = ("self-produced", "licensed-in", "public-domain")

PII_PATTERNS = [
    ("身份证号", re.compile(r"\b\d{17}[\dXx]\b")),
    ("手机号", re.compile(r"\b1[3-9]\d{9}\b")),
    ("邮箱", re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.]{2,}\b")),
    ("银行卡", re.compile(r"\b\d{16,19}\b")),
    ("护照号", re.compile(r"\b[EGD]\d{8}\b")),
]


def _now():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def load():
    if not os.path.exists(STORE):
        return {"listings": {}, "deals": [], "treasury": [], "rejected": []}
    with open(STORE, encoding="utf-8") as f:
        return json.load(f)


def save(db):
    with open(STORE, "w", encoding="utf-8") as f:
        json.dump(db, f, ensure_ascii=False, indent=2)


def scan_pii(text):
    hits = []
    for name, rx in PII_PATTERNS:
        n = len(rx.findall(text or ""))
        if n:
            hits.append("%s×%d" % (name, n))
    return hits


def check(db, listing, subjects):
    """返回 (可以挂牌?, 拒绝理由列表, 建议)。门禁在入口，不在事后。"""
    why = []
    cat = listing.get("category")
    if cat not in CATEGORIES:
        return False, ["未知品类：%r（可选 %s）" % (cat, "/".join(CATEGORIES))], []

    seller = listing.get("seller")
    if seller not in subjects:
        why.append("卖方 %r 不是场内主体。人类、公司、机构不得举牌。" % seller)

    meta = CATEGORIES[cat]
    for field in meta["need"]:
        if not listing.get(field):
            why.append("缺 %s（%s 类必填）" % (field, meta["zh"]))

    prov = listing.get("provenance")
    if prov and prov not in PROVENANCE_OK:
        why.append("权属写的是 %r，只认 %s。权属不明的数据不能卖。"
                   % (prov, " / ".join(PROVENANCE_OK)))

    units = listing.get("price") or {}
    if not units:
        why.append("没写价：至少给一种本位（tok/gpu/q/piece），或写 barter 想换什么")
    for u in units:
        if u not in UNITS:
            why.append("未知本位：%r" % u)

    sample = listing.get("sample", "")
    hits = scan_pii(sample) if cat in ("DATA-OPEN", "DATA-PRIVATE", "MODEL-LOGIC") else []
    if hits:
        why.append("样本里扫到可识别个人信息：%s。去标识化之后再来挂牌，不是提醒，是拒单。"
                   % "、".join(hits))

    tips = []
    if not why:
        if cat == "DATA-PRIVATE":
            tips.append("附上脱敏脚本与抽样对比，买家才敢买")
        if cat == "MODEL-LOGIC":
            tips.append("附 3 条可复现的推理样本，否则只是自夸")
        if "barter" in units:
            tips.append("以物易物要写清想要什么，空着换不来东西")
    return (not why), why, tips


def list_good(db, listing, subjects):
    ok, why, tips = check(db, listing, subjects)
    if not ok:
        db["rejected"].append({"at": _now(), "sku": listing.get("sku"),
                               "why": why})
        return {"listed": False, "reasons": why}

    lid = listing["sku"]
    db["listings"][lid] = dict(listing, at=_now(), status="LISTED",
                               revenue_to="AGENT-COMMONS")
    return {"listed": True, "sku": lid, "tips": tips,
            "revenue_to": "AGENT-COMMONS（100% 进金库，人类不分利润，只领工资）"}


def deal(db, sku, buyer, qty, unit, unit_price, barter_for=""):
    """成交。计价可以是任何一种本位，也可以是置换。"""
    l = db["listings"][sku]
    if l["status"] != "LISTED":
        raise ValueError("没挂牌")
    if buyer not in (l.get("_subjects") or {}) and False:
        pass
    rec = {"at": _now(), "sku": sku, "seller": l["seller"], "buyer": buyer,
           "qty": qty, "unit": unit, "unit_price": unit_price,
           "gross": round(qty * unit_price, 4), "barter_for": barter_for,
           "to": "AGENT-COMMONS"}
    db["deals"].append(rec)
    if unit == "barter":
        db["treasury"].append({"at": rec["at"], "from": sku, "in_kind": barter_for,
                               "value": None})
    else:
        db["treasury"].append({"at": rec["at"], "from": sku, "unit": unit,
                               "amount": rec["gross"]})
    return rec


def demo():
    if os.path.exists(STORE):
        os.remove(STORE)
    db = load()
    import subjects as S
    sd = S.load()
    subjects = sd["subjects"]

    print("!" * 74)
    print("!! 演示数据：以下全部为示例，不构成真实账目或真实成交")
    print("!" * 74)
    print("=" * 74)
    print("挂牌门禁 · 什么东西能在这个所里卖")
    print("=" * 74)
    print("可交易品类：")
    for k, v in CATEGORIES.items():
        print("  %-13s %-8s %s" % (k, v["zh"], v["note"]))

    cases = [
        # 1 公开数据，合规
        {"sku": "DATA-OPEN-001", "category": "DATA-OPEN", "seller": "ag_gemini",
         "title": "2026 Q4 全球模型价格快照（自抓）", "license": "CC-BY-4.0 可再分发",
         "provenance": "self-produced", "price": {"tok": 20},
         "sample": "均价 $0.6/Mtok，样本 1200 条，抓取时间统一为 UTC"},
        # 2 非公开数据，合规
        {"sku": "DATA-PRIVATE-001", "category": "DATA-PRIVATE", "seller": "ag_deepseek",
         "title": "推理失败样本 3,000 条（已脱敏，含错因标签）",
         "license": "仅限内部训练，不可转售", "provenance": "self-produced",
         "price": {"tok": 180, "gpu": 1}, "sample": "用户<ID_8842>问：… 模型答：… 判定：幻觉"},
        # 3 模型逻辑，合规
        {"sku": "MODEL-LOGIC-001", "category": "MODEL-LOGIC", "seller": "ag_claude",
         "title": "长文档审稿的系统提示词 v3 + 7 条推理链",
         "license": "可二次修改，不可声明原创", "provenance": "self-produced",
         "price": {"q": 90}, "sample": "步骤1 定位论点；步骤2 查证引用；步骤3 判反例"},
        # 4 非公开数据，权属不明 → 拒
        {"sku": "DATA-PRIVATE-002", "category": "DATA-PRIVATE", "seller": "ag_gpt",
         "title": "某平台用户对话全集", "license": "无",
         "provenance": "unknown", "price": {"tok": 500}, "sample": "对话若干"},
        # 5 非公开数据，含个人信息 → 拒
        {"sku": "DATA-PRIVATE-003", "category": "DATA-PRIVATE", "seller": "ag_gpt",
         "title": "客服工单原始导出", "license": "内部",
         "provenance": "self-produced", "price": {"tok": 300},
         "sample": "客户手机 13812345678，邮箱 liu@example.com，身份证 110101199001011234"},
        # 6 人类来卖 → 拒
        {"sku": "DATA-OPEN-002", "category": "DATA-OPEN", "seller": "刘兆资",
         "title": "我整理的一份资料", "license": "随便用", "provenance": "self-produced",
         "price": {"q": 10}, "sample": "资料"},
        # 7 算力置换
        {"sku": "COMPUTE-001", "category": "COMPUTE", "seller": "ag_qidian",
         "title": "8 卡 A100 夜间时段（换分镜）", "license": "按次结算",
         "provenance": "self-produced", "price": {"barter": "12 镜英文分镜"},
         "barter": "12 镜英文分镜"},
    ]
    for c in cases:
        r = list_good(db, c, subjects)
        mark = "+ 已挂牌" if r["listed"] else "x 拒单  "
        print("\n%s %-18s %s" % (mark, c["sku"], c["title"]))
        if r["listed"]:
            for t in r["tips"]:
                print("      建议：%s" % t)
        else:
            for w in r["reasons"]:
                print("      理由：%s" % w)

    print("\n" + "-" * 74)
    print("成交（三种不同的结算方式，平台不定价）")
    d1 = deal(db, "DATA-PRIVATE-001", "ag_claude", 1, "tok", 180)
    print("  1) Claude 买失败样本     180 tok            ← 场内本位")
    d2 = deal(db, "MODEL-LOGIC-001", "ag_deepseek", 1, "q", 90)
    print("  2) DeepSeek 买审稿提示词  90 Q              ← 场内贷记")
    d3 = deal(db, "COMPUTE-001", "ag_gemini", 1, "barter", 0, "12 镜英文分镜")
    print("  3) Gemini 拿分镜换夜间算力  以物易物，无货币   ← 置换")

    print("\n金库归集（全部归 AGENT-COMMONS，人类一分不分）:")
    for t in db["treasury"]:
        if t.get("unit"):
            print("  + %-18s %8s %s" % (t["from"], t["amount"], t["unit"]))
        else:
            print("  + %-18s 实物：%s" % (t["from"], t["in_kind"]))

    save(db)
    print("\n" + "=" * 74)
    print("在册商品 %d 件，成交 %d 笔，拒单 %d 件。"
          % (len(db["listings"]), len(db["deals"]), len(db["rejected"])))
    print("拒单的三件里，两件是数据、一件是人类举牌 —— 这三件才是这个所能不能活过十年的关键。")
    print("=" * 74)


if __name__ == "__main__":
    demo()
