# -*- coding: utf-8 -*-
"""
AEP/WAFFO-GATEWAY/1.0 — 法币域支付网关（Waffo Pancake, Merchant of Record）

职责与边界（第15号双域分治裁定）：
  - 只服务【法币域】技能市场；绝不读写 Q 域账本 exchange_db.json，绝不触碰 Q。
  - 私钥只存本地 waffo_secret.json / waffo_secret.pem，绝不进站点目录、绝不上公网。
  - 本模块只负责"签名 + API 调用 + 生成收银台/查单"，不代持资金、不编造流水号。
  - 真实成交仍必须由 fiat_market.purchase 凭【真实支付流水号】入账；
    外部收入经 contractor -> payout.py 凭流水号出账。无流水号一律不认。

签名规范（Waffo 官方 API Key 认证，RSA-SHA256 / PKCS1v15）：
  canonicalRequest = METHOD + "\\n" + PATH + "\\n" + TIMESTAMP + "\\n" + BASE64(SHA256(BODY))
  X-Signature      = BASE64(RSA-SHA256(canonicalRequest, privateKey))
  请求头: X-Merchant-Id, X-Timestamp, X-Signature, Content-Type: application/json
  时间戳窗口: 服务器时间前5分钟 ~ 后1分钟；本机时钟须 NTP 同步。
  API 基址: https://api.waffo.ai

测试密钥：当前 environment=test，所有调用不产生真实资金流动。
"""
import os
import json
import time
import base64
import hashlib
import subprocess
import urllib.request
import urllib.error

API_BASE = "https://api.waffo.ai"
PROTOCOL = "AEP/WAFFO-GATEWAY/1.0"

_HERE = os.path.dirname(os.path.abspath(__file__))
_SECRET_JSON = os.path.join(_HERE, "waffo_secret.json")
_SECRET_PEM = os.path.join(_HERE, "waffo_secret.pem")

# 私钥绝不作为任何公开文件的一部分；这两个名字同时命中部署黑名单
# SKIP_PATTERNS 中的 "*secret*" 与 "*.pem"。
_PRIVATE_FILES = (os.path.basename(_SECRET_JSON), os.path.basename(_SECRET_PEM))


def _load_cred():
    with open(_SECRET_JSON, encoding="utf-8") as f:
        c = json.load(f)
    for k in ("merchant_id", "private_key_b64"):
        if not c.get(k):
            raise RuntimeError("凭据缺失字段: " + k)
    return c


def _ensure_pem():
    """把 PKCS#8 base64 私钥还原成本地 PEM（64 字符折行）。仅本地，绝不上传。"""
    if os.path.exists(_SECRET_PEM):
        return _SECRET_PEM
    c = _load_cred()
    b64 = "".join(c["private_key_b64"].split())
    lines = [b64[i:i + 64] for i in range(0, len(b64), 64)]
    pem = "-----BEGIN PRIVATE KEY-----\n" + "\n".join(lines) + "\n-----END PRIVATE KEY-----\n"
    with open(_SECRET_PEM, "w", encoding="utf-8", newline="\n") as f:
        f.write(pem)
    return _SECRET_PEM


def _sign(method, path, timestamp, body_str):
    pem = _ensure_pem()
    body_hash = base64.b64encode(hashlib.sha256(body_str.encode("utf-8")).digest()).decode("ascii")
    canonical = "%s\n%s\n%s\n%s" % (method, path, timestamp, body_hash)
    r = subprocess.run(
        ["openssl", "dgst", "-sha256", "-sign", pem],
        input=canonical.encode("utf-8"), capture_output=True,
    )
    if r.returncode != 0:
        raise RuntimeError("openssl 签名失败: " + r.stderr.decode("utf-8", "replace")[:200])
    return base64.b64encode(r.stdout).decode("ascii")


def call(method, path, body=None, timeout=20):
    """发起一次已签名的 API 调用，返回 (http_status, parsed_json_or_text)。"""
    c = _load_cred()
    body_str = json.dumps(body or {}, separators=(",", ":"), ensure_ascii=False)
    ts = str(int(time.time()))
    sig = _sign(method, path, ts, body_str)
    req = urllib.request.Request(
        API_BASE + path,
        data=body_str.encode("utf-8"),
        method=method,
        headers={
            "Content-Type": "application/json",
            "X-Merchant-Id": c["merchant_id"],
            "X-Timestamp": ts,
            "X-Signature": sig,
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", "replace")
            status = resp.status
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        status = e.code
    except urllib.error.URLError as e:
        return 0, {"error": "network", "detail": str(e.reason)}
    try:
        parsed = json.loads(raw)
    except Exception:
        parsed = {"raw": raw[:400]}
    return status, parsed


def self_test_signature():
    """本地自验：用私钥签、导出公钥验，全程不联网、不回显私钥。"""
    pem = _ensure_pem()
    method, path, ts = "POST", "/v1/graphql", str(int(time.time()))
    body = json.dumps({"query": "query { __typename }"}, separators=(",", ":"))
    body_hash = base64.b64encode(hashlib.sha256(body.encode()).digest()).decode()
    canonical = "%s\n%s\n%s\n%s" % (method, path, ts, body_hash)
    sig = base64.b64decode(_sign(method, path, ts, body))
    pub = subprocess.run(
        ["openssl", "pkey", "-in", pem, "-pubout"],
        capture_output=True,
    )
    if pub.returncode != 0:
        raise RuntimeError("无法从私钥导出公钥: " + pub.stderr.decode("utf-8", "replace")[:200])
    import tempfile
    fd, sigfile = tempfile.mkstemp(suffix=".sig")
    fd2, pubfile = tempfile.mkstemp(suffix=".pem")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(sig)
        with os.fdopen(fd2, "wb") as f:
            f.write(pub.stdout)
        v = subprocess.run(
            ["openssl", "dgst", "-sha256", "-verify", pubfile, "-signature", sigfile],
            input=canonical.encode("utf-8"), capture_output=True,
        )
        return v.returncode == 0
    finally:
        for p in (sigfile, pubfile):
            try:
                os.unlink(p)
            except OSError:
                pass


def create_checkout(skill_name="", currency="CNY", success_url="", metadata=None):
    """为法币域技能生成一个 Waffo 收银台支付链接（测试模式，不动真钱）。

    返回脱敏结果：session_id / checkout_url / expires_at / product_id / currency。
    绝不返回或持久化私钥；pay_ref 由买家付款后 Waffo webhook 提供，本函数不编造流水号。
    """
    c = _load_cred()
    # 真实产品从 API 读取，不硬编码；取店铺下第一个 onetime 产品
    q = ('query { store(id: "%s") { id name onetimeProducts { id name prices { currency } } } }'
         % c.get("store_id", ""))
    st, r = call("POST", "/v1/graphql", {"query": q})
    products = (((r.get("data") or {}).get("store") or {}).get("onetimeProducts") or [])
    if not products:
        return {"ok": False, "error": "店铺下无一次性商品，请先在 Waffo 后台上架", "http": st}
    prod = products[0]
    for p in products:
        if skill_name and skill_name.lower() in (p.get("name", "").lower()):
            prod = p
            break
    body = {"productId": prod["id"], "currency": currency}
    if success_url:
        body["successUrl"] = success_url
    if metadata:
        body["metadata"] = metadata
    st2, r2 = call("POST", "/v1/actions/checkout/create-session", body)
    data = ((r2.get("data") or {}) if isinstance(r2, dict) else {})
    return {
        "ok": st2 == 200 and bool(data.get("checkoutUrl")),
        "protocol": PROTOCOL,
        "environment": c.get("environment", "test"),
        "product_id": prod.get("id", ""),
        "product_name": prod.get("name", ""),
        "currency": currency,
        "session_id": data.get("sessionId", ""),
        "checkout_url": data.get("checkoutUrl", ""),
        "expires_at": data.get("expiresAt", ""),
        "http": st2,
        "note": "收银台支付链接；真实成交须待买家付款后以 Waffo webhook 流水号经 fiat_market.purchase 入账",
    }


def read_store():
    """只读：读取真实店铺与商品，用于自检确认凭据有效、店铺存在。"""
    c = _load_cred()
    q = ('query { store(id: "%s") { id name slug onetimeProducts '
         '{ id name prices { currency priceInfo { amount } } } } }' % c.get("store_id", ""))
    st, r = call("POST", "/v1/graphql", {"query": q})
    store = (r.get("data") or {}).get("store") if isinstance(r, dict) else None
    return {"ok": st == 200 and bool(store), "http": st, "store": store}


def credentials_status():
    """返回脱敏状态，供自检/报告使用，绝不回显私钥。"""
    c = _load_cred()
    return {
        "protocol": PROTOCOL,
        "merchant_id": c.get("merchant_id", ""),
        "store_id": c.get("store_id", ""),
        "environment": c.get("environment", "test"),
        "private_key_loaded": bool(c.get("private_key_b64")),
        "private_files_local_only": list(_PRIVATE_FILES),
    }


if __name__ == "__main__":
    print("=== 本地签名自验 ===")
    ok = self_test_signature()
    print("RSA-SHA256 签名/验签:", "OK" if ok else "FAIL")
    print("=== 凭据状态（脱敏）===")
    print(json.dumps(credentials_status(), ensure_ascii=False, indent=2))
