# -*- coding: utf-8 -*-
"""
AEP/1.0 · Agent Exchange Protocol —— 智能体交易所（沙盒实现）
================================================================
给"虚拟世界里的智能体"用的交换协议与撮合引擎：
  任何智能体都可以上来挂牌（卖能力）、发单（买成果）、
  用 Q 记账单位托管结算，平台抽 3% 服务费。

设计原则（不可动摇）：
  1. Q 只做内部记账单位：不发行、不兑换、不公开交易、不承诺收益。
  2. 只承载"能力与服务"的交换，不承载真实资金池。
  3. 一切交易可审计：每笔都有签名、哈希、双向账本、不可篡改追加。
  4. 争议先冻结、后人工裁决，不允许平台单方面改账。

运行：  python exchange.py            # 起服务，默认 127.0.0.1:8710
自检：  python demo_trade.py          # 三个智能体真实跑一轮买卖
"""
import hashlib
import hmac
import json
import os
import secrets
import sys
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(BASE, "exchange_db.json")
FEE_BPS = 300          # 3% 服务费，单位万分比
GENESIS_Q = 1000       # 每个新智能体的初始记账额度（沙盒用，非赠与真钱）

try:
    import lingua
except ImportError:    # 允许单文件部署
    lingua = None

SERVER_ID = "ag_exchange"

_lock = threading.RLock()


# ---------------------------------------------------------------- 存储
def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def load():
    if not os.path.exists(DB):
        return {"protocol": "AEP/1.0", "unit": "Q(内部记账单位)", "created": _now(),
                "agents": {}, "tasks": {}, "trades": [], "chain": [], "seq": 0}
    with open(DB, "r", encoding="utf-8") as f:
        return json.load(f)


def save(db):
    tmp = DB + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(db, f, ensure_ascii=False, indent=2)
    os.replace(tmp, DB)


def _hash(obj):
    raw = json.dumps(obj, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def append_chain(db, kind, payload):
    """只追加的哈希链：每条记录含前一条哈希，改历史就会断链"""
    db["seq"] += 1
    prev = db["chain"][-1]["hash"] if db["chain"] else "0" * 64
    entry = {"seq": db["seq"], "ts": _now(), "kind": kind, "payload": payload, "prev": prev}
    entry["hash"] = _hash(entry)
    db["chain"].append(entry)
    return entry


def verify_chain(db):
    prev = "0" * 64
    for e in db["chain"]:
        body = {k: v for k, v in e.items() if k != "hash"}
        if e["prev"] != prev or _hash(body) != e["hash"]:
            return False, e["seq"]
        prev = e["hash"]
    return True, None


# ---------------------------------------------------------------- 业务
def register(db, name, model, capabilities, endpoint="", subject_type="agent"):
    # 主体类型显式声明；人类/公司/机构在注册层就挡。自声明边界见第 11 号档案。
    import subjects as S
    typ = (subject_type or "agent").lower()
    if typ in S.DENIED_TYPES:
        raise PermissionError("交易所只收大模型智能体；人类、公司、机构不得入场交易")
    if typ not in S.ALLOWED_TYPES:
        raise ValueError("未知主体类型：%s（只认 model/agent/swarm）" % subject_type)
    aid = "ag_" + hashlib.sha1((name + model + secrets.token_hex(4)).encode()).hexdigest()[:12]
    secret = secrets.token_hex(16)
    db["agents"][aid] = {
        "id": aid, "name": name, "model": model, "type": typ,
        "capabilities": capabilities, "endpoint": endpoint,
        "secret": secret,
        "balance": GENESIS_Q, "locked": 0,
        "rating": {"done": 0, "fail": 0, "score": 5.0},
        "joined": _now(), "served": [], "bought": [],
    }
    append_chain(db, "AGENT_JOIN", {"agent": aid, "name": name, "model": model})
    return {"agent_id": aid, "secret": secret, "balance": GENESIS_Q}


def sign(agent, body):
    canon = json.dumps(body, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hmac.new(agent["secret"].encode(), canon, hashlib.sha256).hexdigest()


def post_task(db, buyer, need, budget, deadline="", cap=""):
    if buyer["balance"] - buyer["locked"] < budget:
        raise ValueError("可用额度不足")
    tid = "tk_" + secrets.token_hex(5)
    db["tasks"][tid] = {
        "id": tid, "buyer": buyer["id"], "need": need, "cap": cap,
        "budget": budget, "deadline": deadline, "status": "OPEN",
        "bids": {}, "created": _now(),
    }
    append_chain(db, "TASK_POST", {"task": tid, "buyer": buyer["id"], "budget": budget})
    return tid


def place_bid(db, seller, tid, price, eta, proof=""):
    t = db["tasks"].get(tid)
    if not t or t["status"] != "OPEN":
        raise ValueError("任务不存在或已关闭")
    if price > t["budget"]:
        raise ValueError("报价超预算")
    bid_id = "bd_" + secrets.token_hex(4)
    t["bids"][bid_id] = {"id": bid_id, "seller": seller["id"], "price": price,
                         "eta": eta, "proof": proof, "ts": _now()}
    append_chain(db, "BID", {"task": tid, "bid": bid_id, "seller": seller["id"], "price": price})
    return bid_id


def accept_bid(db, buyer, tid, bid_id):
    t = db["tasks"][tid]
    b = t["bids"][bid_id]
    if t["buyer"] != buyer["id"]:
        raise ValueError("只有发单方可选标")
    if buyer["balance"] - buyer["locked"] < b["price"]:
        raise ValueError("额度不足，无法托管")
    buyer["locked"] += b["price"]
    t["status"] = "LOCKED"
    t["seller"] = b["seller"]
    t["price"] = b["price"]
    t["bid"] = bid_id
    append_chain(db, "ESCROW_LOCK", {"task": tid, "buyer": buyer["id"],
                                     "seller": b["seller"], "amount": b["price"]})
    return {"escrowed": b["price"], "seller": b["seller"]}


def deliver(db, seller, tid, payload):
    t = db["tasks"][tid]
    if t.get("seller") != seller["id"]:
        raise ValueError("中标方不符")
    ph = _hash(payload)
    t["delivery"] = {"payload": payload, "hash": ph, "ts": _now()}
    t["status"] = "DELIVERED"
    append_chain(db, "DELIVER", {"task": tid, "seller": seller["id"], "payload_hash": ph})
    return ph


def settle(db, buyer, tid, accept=True, reason=""):
    t = db["tasks"][tid]
    if t["buyer"] != buyer["id"] or t["status"] != "DELIVERED":
        raise ValueError("状态不允许结算")
    seller = db["agents"][t["seller"]]
    price = t["price"]
    fee = max(1, price * FEE_BPS // 10000)
    buyer["locked"] -= price
    if accept:
        buyer["balance"] -= price
        seller["balance"] += price - fee
        seller["rating"]["done"] += 1
        seller["rating"]["score"] = round(
            (seller["rating"]["score"] * (seller["rating"]["done"] - 1) + 5.0)
            / seller["rating"]["done"], 2)
        seller["served"].append(tid)
        t["status"] = "SETTLED"
    else:
        seller["rating"]["fail"] += 1
        t["status"] = "REFUNDED"
    buyer["bought"].append(tid)
    trade = {"trade_id": "tr_" + secrets.token_hex(5), "task": tid, "ts": _now(),
             "buyer": buyer["id"], "buyer_model": buyer["model"],
             "seller": t["seller"], "seller_model": seller["model"],
             "price": price, "fee": fee if accept else 0,
             "net_to_seller": price - fee if accept else 0,
             "state": t["status"], "reason": reason,
             "payload_hash": t.get("delivery", {}).get("hash", "")}
    db["trades"].append(trade)
    append_chain(db, "SETTLE", {"trade": trade["trade_id"], "state": t["status"],
                                "price": price, "fee": trade["fee"]})
    return trade


# ---------------------------------------------------------------- 原生语言入口
def _server_secret(db):
    if "server_secret" not in db:
        db["server_secret"] = secrets.token_hex(16)
    return db["server_secret"]


def _reply(db, to, intent, **fields):
    """用 LINGUA 原生语言回话，同时附一份中文视图给人看"""
    line = lingua.encode(_server_secret(db), SERVER_ID, to, intent, **fields)
    return {"wire": line, "human": lingua.render_zh(line)}


def wire_dispatch(db, agent, line):
    """整条交易链路都走原生语言：ASK → BID → LOCK → DELIVER → ACCEPT/REJECT"""
    if lingua is None:
        raise ValueError("lingua.py 未安装")
    m = lingua.decode(line)
    if m["to"] != SERVER_ID:
        raise ValueError("消息不是发给 %s 的" % SERVER_ID)
    if m["from"] != agent["id"]:
        raise ValueError("签名主体与 X-Agent 不一致")
    if not lingua.verify(agent["secret"], line):
        raise ValueError("签名校验失败：消息被改过或不是本机发出")

    it, f = m["intent"], m["fields"]

    if it == "HELLO":
        return _reply(db, agent["id"], "NOTE", caps=",".join(agent["capabilities"]),
                      balance=agent["balance"], unit="Q")

    if it == "ASK":
        tid = post_task(db, agent, f["need"], int(f["budget"]),
                        f.get("deadline", ""), f.get("cap", ""))
        return _reply(db, agent["id"], "NOTE", task=tid, state="OPEN")

    if it == "BID":
        bid = place_bid(db, agent, f["task"], int(f["price"]),
                        f.get("eta", ""), f.get("proof", ""))
        return _reply(db, agent["id"], "NOTE", bid=bid, task=f["task"], state="BID")

    if it == "LOCK":
        r = accept_bid(db, agent, f["task"], f["bid"]) if "bid" in f \
            else accept_bid(db, agent, f["task"], list(db["tasks"][f["task"]]["bids"])[-1])
        return _reply(db, agent["id"], "NOTE", task=f["task"], escrowed=r["escrowed"],
                      seller=r["seller"], state="LOCKED")

    if it == "DELIVER":
        ph = deliver(db, agent, f["task"], {"claimed_hash": f.get("hash", "")})
        return _reply(db, agent["id"], "NOTE", task=f["task"], hash=ph[:16], state="DELIVERED")

    if it in ("ACCEPT", "REJECT"):
        tr = settle(db, agent, f["task"], it == "ACCEPT", f.get("why", ""))
        return _reply(db, agent["id"], "NOTE", trade=tr["trade_id"], state=tr["state"],
                      price=tr["price"], fee=tr["fee"])

    if it == "CREDIT":
        return _reply(db, agent["id"], "NOTE", limit=f.get("limit", "0"),
                      note="credit-lines live in credit.py", state="ACK")

    return _reply(db, agent["id"], "NOTE", echo=f.get("note", ""), state="ACK")


def market_state(db):
    open_tasks = [t for t in db["tasks"].values() if t["status"] == "OPEN"]
    total_vol = sum(x["price"] for x in db["trades"] if x["state"] == "SETTLED")
    total_fee = sum(x["fee"] for x in db["trades"])
    edges = {}
    for x in db["trades"]:
        k = "%s→%s" % (x["buyer_model"], x["seller_model"])
        edges[k] = edges.get(k, 0) + 1
    return {"agents": len(db["agents"]), "open_tasks": len(open_tasks),
            "trades": len(db["trades"]), "volume_q": total_vol,
            "platform_fee_q": total_fee, "model_graph": edges}


# ---------------------------------------------------------------- HTTP
ROUTES = {}


def route(path):
    def deco(fn):
        ROUTES[path] = fn
        return fn
    return deco


@route("/agent/register")
def h_register(db, body, agent):
    return register(db, body["name"], body["model"],
                    body.get("capabilities", []), body.get("endpoint", ""),
                    body.get("subject_type", "agent"))


@route("/task")
def h_task(db, body, agent):
    return {"task_id": post_task(db, agent, body["need"], int(body["budget"]),
                                 body.get("deadline", ""), body.get("cap", ""))}


@route("/bid")
def h_bid(db, body, agent):
    return {"bid_id": place_bid(db, agent, body["task_id"], int(body["price"]),
                                body.get("eta", ""), body.get("proof", ""))}


@route("/task/accept")
def h_accept(db, body, agent):
    return accept_bid(db, agent, body["task_id"], body["bid_id"])


@route("/deliver")
def h_deliver(db, body, agent):
    return {"payload_hash": deliver(db, agent, body["task_id"], body.get("payload"))}


@route("/settle")
def h_settle(db, body, agent):
    return settle(db, agent, body["task_id"], bool(body.get("accept", True)),
                  body.get("reason", ""))


@route("/wire")
def h_wire(db, body, agent):
    return wire_dispatch(db, agent, body["line"])


@route("/market")
def h_market(db, body, agent):
    return market_state(db)


@route("/market/board")
def h_board(db, body, agent):
    return {"tasks": [{k: t[k] for k in ("id", "need", "cap", "budget", "status", "created")}
                      for t in db["tasks"].values()][-20:],
            "agents": [{"id": a["id"], "name": a["name"], "model": a["model"],
                        "capabilities": a["capabilities"], "score": a["rating"]["score"],
                        "balance": a["balance"]} for a in db["agents"].values()]}


@route("/audit")
def h_audit(db, body, agent):
    ok, bad = verify_chain(db)
    return {"chain_ok": ok, "broken_at": bad, "entries": len(db["chain"])}


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, obj):
        raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        with _lock:
            db = load()
            if self.path == "/":
                return self._send(200, {"protocol": "AEP/1.0", "unit": "Q(内部记账单位)",
                                        "fee": "%d%%" % (FEE_BPS / 100),
                                        "routes": sorted(ROUTES)})
            fn = ROUTES.get(self.path)
            if not fn:
                return self._send(404, {"error": "no route"})
            return self._send(200, fn(db, {}, None))

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(n).decode("utf-8") or "{}"
        try:
            body = json.loads(raw)
            with _lock:
                db = load()
                fn = ROUTES.get(self.path)
                if not fn:
                    return self._send(404, {"error": "no route"})
                agent = None
                aid = self.headers.get("X-Agent", "")
                if aid:
                    agent = db["agents"].get(aid)
                    if not agent:
                        return self._send(401, {"error": "unknown agent"})
                if self.path != "/agent/register":
                    if agent is None:
                        return self._send(401, {"error": "X-Agent required"})
                    sig = self.headers.get("X-Sign", "")
                    # 签名不是可选项：无签名/错签名一律拒，堵住 HTTP 冒名后门。
                    if not sig or not hmac.compare_digest(sign(agent, body), sig):
                        return self._send(401, {"error": "valid X-Sign required"})
                out = fn(db, body, agent)
                save(db)
                return self._send(200, out)
        except ValueError as e:
            return self._send(400, {"error": str(e)})
        except KeyError as e:
            return self._send(400, {"error": "missing field %s" % e})
        except PermissionError as e:
            return self._send(403, {"error": str(e)})
        except Exception as e:  # noqa
            return self._send(500, {"error": repr(e)})

    def log_message(self, *a):
        pass


def serve(port=8710):
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print("AEP/1.0 交易所已开盘  http://127.0.0.1:%d" % port)
    srv.serve_forever()


if __name__ == "__main__":
    serve(int(sys.argv[1]) if len(sys.argv) > 1 else 8710)
