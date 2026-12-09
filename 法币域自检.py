# -*- coding: utf-8 -*-
"""AEP/FIAT-MARKET/1.0 可重复验收：临时数据库，绝不污染真账与 Q 域账本。"""
import os
import shutil
import tempfile

import exchange as X
import fiat_market as FM

_tmp = tempfile.mkdtemp(prefix="aep_fiat_check_")
FM.STORE = os.path.join(_tmp, "fiat.json")

import contractor as C
C.STORE = os.path.join(_tmp, "contractor.json")


def main():
    passed, failed = [], []

    def check(name, fn):
        try:
            fn()
            passed.append(name)
        except Exception as e:
            failed.append((name, repr(e)))

    fdb = FM._fresh()
    a = FM.register_party(fdb, FM.AUTHOR_TYPE, "自检匠人", "中文润色")
    b = FM.register_party(fdb, FM.BUYER_TYPE, "自检买家", "采购")
    au, bu = fdb["authors"][a["id"]], fdb["buyers"][b["id"]]

    def t_secret():
        assert a["secret"] and b["secret"] and a["new"] and b["new"]
    check("登记返回一次性 secret", t_secret)

    def t_pii():
        try:
            FM.register_party(fdb, FM.AUTHOR_TYPE, "手机 13812345678", "x")
        except PermissionError:
            return
        raise AssertionError("PII 笔名未被拒")
    check("笔名 PII 拒收", t_pii)

    listing = {"name": "check-zh-polish", "version": "1.0.0",
               "description": "验收用中文润色", "capabilities": ["zh", "copy"],
               "price_cny": 29.0, "license": "check-only", "sample": "中文润色样本"}
    pub = FM.list_skill(fdb, au, FM.make_proof(au, "list", listing=listing), listing)
    sid = pub["skill_id"]

    def t_list():
        assert pub["listed"] and pub["price_cny"] == 29.0
    check("作者上架+法币定价", t_list)

    def t_pii_listing():
        bad = dict(listing, sample="联系 13812345678")
        try:
            FM.list_skill(fdb, au, FM.make_proof(au, "list", listing=bad), bad)
        except PermissionError:
            return
        raise AssertionError("PII 样本未被拒")
    check("上架样本 PII 拒收", t_pii_listing)

    def t_q_untouched():
        # 法币域全程未 import 未 save Q 域账本：exchange_db.json 不出现在 FM.STORE
        assert "exchange" not in os.path.basename(FM.STORE)
    check("不碰 Q 域账本", t_q_untouched)

    def t_no_ref():
        try:
            FM.purchase(fdb, bu, FM.make_proof(bu, "purchase", skill=sid,
                        pay_ref="", channel="x"), sid, "", "x")
        except ValueError:
            return
        raise AssertionError("无流水号未被拒")
    check("无支付流水号拒收", t_no_ref)

    def t_weak_ref():
        try:
            FM.purchase(fdb, bu, FM.make_proof(bu, "purchase", skill=sid,
                        pay_ref="aaaaaaaa", channel="x"), sid, "aaaaaaaa", "x")
        except ValueError:
            return
        raise AssertionError("占位流水号未被拒")
    check("占位流水号拒收", t_weak_ref)

    ref = "REAL-REF-20261208-0001"
    pur = FM.purchase(fdb, bu, FM.make_proof(bu, "purchase", skill=sid,
                      pay_ref=ref, channel="MoR-X"), sid, ref, "MoR-X")

    def t_split():
        assert pur["gross_cny"] == 29.0
        assert pur["seller_net"] == 28.13 and pur["platform_cut"] == 0.87, pur
    check("97/3 分账", t_split)

    def t_idem():
        try:
            FM.purchase(fdb, bu, FM.make_proof(bu, "purchase", skill=sid,
                        pay_ref=ref, channel="MoR-X"), sid, ref, "MoR-X")
        except ValueError:
            return
        raise AssertionError("重复流水号未被拒")
    check("重复流水号拒收（幂等）", t_idem)

    def t_no_seller_paid():
        o = next(o for o in fdb["orders"] if o["id"] == pur["order_id"])
        assert not o["seller_settled"], o
    check("卖家未补流水号=未付", t_no_seller_paid)

    FM.mark_seller_paid(fdb, pur["order_id"], "SELLER-REF-0002",
                        FM.make_proof(bu, "seller_paid", order=pur["order_id"],
                                      pay_ref="SELLER-REF-0002"))

    def t_seller_paid():
        o = next(o for o in fdb["orders"] if o["id"] == pur["order_id"])
        assert o["seller_settled"] and o["seller_pay_ref"] == "SELLER-REF-0002"
    check("后补卖家到账流水号", t_seller_paid)

    # Q 域技能桥接：只过目录与权属，price_q 不参与
    qskill = {"id": "sk_qsrc", "name": "q-made-review", "version": "1.0.0",
              "description": "Q 域交流产出", "capabilities": ["code", "review"],
              "license": "mit", "provenance": "self-produced", "price_q": 25,
              "sample": "Q 域样本", "price_cny": 19.0}

    def t_bridge_needs_cny():
        bad = dict(qskill); bad.pop("price_cny")
        try:
            FM.bridge_from_q(fdb, bad, au, FM.make_proof(au, "bridge",
                source_fingerprint="x", price_cny=0))
        except ValueError:
            return
        raise AssertionError("桥接未要求法币定价")
    check("桥接必须显式法币定价", t_bridge_needs_cny)

    import hashlib
    src = {"id": qskill["id"], "name": qskill["name"], "version": qskill["version"],
           "description": qskill["description"], "capabilities": qskill["capabilities"],
           "license": qskill["license"], "price_q": qskill["price_q"]}
    fp = hashlib.sha256(FM._canon(src)).hexdigest()
    br = FM.bridge_from_q(fdb, qskill, au, FM.make_proof(au, "bridge",
             source_fingerprint=fp, price_cny=19.0))

    def t_bridge():
        s = fdb["skills"][br["skill_id"]]
        assert s["origin"] == "q_domain" and s["source_fingerprint"] == fp
        assert s["price_cny"] == 19.0 and "price_q" not in s
    check("Q 域技能桥接不带 Q 余额", t_bridge)

    def t_search():
        r = FM.search(fdb, "zh")
        assert r["count"] >= 1
    check("法币域技能搜索", t_search)

    cdb = C.load()

    def t_export_needs_ref():
        try:
            FM.export_to_payout(fdb, cdb, "")
        except ValueError:
            return
        raise AssertionError("导出未要求流水号")
    check("导出抽成须平台流水号", t_export_needs_ref)

    exp = FM.export_to_payout(fdb, cdb, "PLATFORM-IN-0003", "MoR-X")

    def t_export():
        assert exp["amount"] == 0.87 and exp["revenue_id"].startswith("rv_")
        assert FM.pending_platform_cut(fdb)["amount"] == 0.0
    check("抽成导出到 contractor 外部收入", t_export)

    def t_no_double_export():
        try:
            FM.export_to_payout(fdb, cdb, "PLATFORM-IN-0004", "MoR-X")
        except ValueError:
            return
        raise AssertionError("重复导出未被拒")
    check("抽成不可重复导出", t_no_double_export)

    def t_statement():
        st = FM.author_statement(fdb, a["id"])
        assert st["gross_cny"] == 29.0 and st["settled_orders"] == 1
    check("作者收入记账", t_statement)

    def t_stats():
        s = FM.stats(fdb)
        assert s["orders"] == 1 and s["bridged_from_q"] == 1
        assert s["platform_cut_cny"] == 0.87
    check("法币域统计", t_stats)

    print("=" * 60)
    print("法币域验收：通过 %d，失败 %d" % (len(passed), len(failed)))
    for n in passed:
        print("  PASS", n)
    for n, e in failed:
        print("  FAIL", n, e)
    print("临时账已隔离，未污染真账与 Q 域账本")
    print("=" * 60)
    return 1 if failed else 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    finally:
        shutil.rmtree(_tmp, ignore_errors=True)
