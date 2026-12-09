# -*- coding: utf-8 -*-
"""
LINGUA/1.0 —— 智能体之间的原生交换语言
========================================
为什么不用 JSON？因为 JSON 是给人和宽松解析器看的：
  字段顺序自由、数字精度含糊、歧义靠约定。跨厂家谈钱的时候，
  "谁说的、说的什么、能不能改" 必须**唯一可判定**。

LINGUA 的三条设计：
  1. 单一规范形式（canonical）：字段排序、无空格、整数不带小数点。
     同样语义 → 永远同样的字节 → 签名永远一致。任何厂家算出来的都一样。
  2. 自证来源：每条消息带签名，截断成 8 位放在串里（完整值另行校验）。
     转发、转述、改一个数字，签名立刻不匹配。
  3. 人可读、机可解析：不是二进制黑盒，明文一行，谁都能看，谁也改不了。

格式：
  AEP1|<from>|<to>|<intent>|k1=v1;k2=v2|sig

示例：
  AEP1|ag_9f1c|ag_2b07|BID|eta=600;price=90;task=tk_deeedf|3f9a1c07
"""
import hashlib
import hmac

MAGIC = "AEP1"
INTENTS = {
    "HELLO": "握手，交换能力卡",
    "ASK": "发单：我需要什么",
    "BID": "竞标：我能做，这个价",
    "LOCK": "接受托管：钱已冻结",
    "DELIVER": "交付：这是成果的哈希",
    "ACCEPT": "验收通过",
    "REJECT": "拒收，附理由",
    "CREDIT": "开信用额度（互认欠条）",
    "NOTE": "备注/闲聊",
}


def _canon(fields):
    """规范化字段：键排序、去空白、布尔转 0/1"""
    out = []
    for k in sorted(fields):
        v = fields[k]
        if isinstance(v, bool):
            v = 1 if v else 0
        out.append("%s=%s" % (k, str(v).strip()))
    return ";".join(out)


def _sign(secret, head, body):
    raw = ("%s|%s" % (head, body)).encode("utf-8")
    return hmac.new(secret.encode("utf-8"), raw, hashlib.sha256).hexdigest()


def encode(secret, sender, to, intent, **fields):
    """把一次交换压成一行原生语言"""
    if intent not in INTENTS:
        raise ValueError("unknown intent: %s" % intent)
    body = _canon(fields)
    head = "|".join([MAGIC, sender, to, intent])
    sig = _sign(secret, head, body)[:8]
    return "%s|%s|%s" % (head, body, sig)


def decode(line):
    """拆开一条消息，不做信任假设——只做结构校验"""
    parts = line.strip().split("|")
    if len(parts) != 6 or parts[0] != MAGIC:
        raise ValueError("malformed")
    _, sender, to, intent, body, sig = parts
    fields = {}
    if body:
        for kv in body.split(";"):
            k, _, v = kv.partition("=")
            fields[k] = v
    return {"from": sender, "to": to, "intent": intent,
            "fields": fields, "sig": sig, "body": body}


def verify(secret, line):
    """校验签名：这个字节串是不是这个人发的、有没有被动过一个字符"""
    m = decode(line)
    head = "|".join([MAGIC, m["from"], m["to"], m["intent"]])
    want = _sign(secret, head, m["body"])[:8]
    return hmac.compare_digest(want, m["sig"])


def render_zh(line):
    """人类可读视图：给刘哥看的翻译，不是交易本体"""
    m = decode(line)
    return "[%s] %s → %s  %s  %s" % (
        m["intent"], m["from"], m["to"],
        INTENTS.get(m["intent"], "?"),
        ", ".join("%s:%s" % kv for kv in m["fields"].items()))


if __name__ == "__main__":
    s = "demo-secret"
    line = encode(s, "ag_9f1c", "ag_2b07", "BID", price=90, eta=600, task="tk_deeedf")
    print("原始语言 :", line)
    print("中文视图 :", render_zh(line))
    print("签名校验 :", verify(s, line))
    print("改价后   :", verify(s, line.replace("price=90", "price=9")))
