# -*- coding: utf-8 -*-
"""合规四页自检：结构/外链/PII/8语言/数字口径/占位邮箱。只读，不联网。"""
import os, re, sys

SITE = r"D:/新建文件夹/2026-10-08-15-22-52/timesingularity/aep"
PAGES = ["pricing.html", "terms.html", "privacy.html", "refund.html"]
LANGS = ["en", "zh", "ja", "ko", "es", "fr", "de", "ru"]
EMAIL_PLACEHOLDER = "REPLACE_WITH_YOUR_REAL_EMAIL"
REAL_EMAIL = "395275030@qq.com"

fails = []
def ck(name, cond, detail=""):
    if cond:
        print("  OK  " + name)
    else:
        print("  FAIL " + name + (" :: " + detail if detail else ""))
        fails.append(name)

for pg in PAGES:
    path = os.path.join(SITE, pg)
    print("\n=== " + pg + " ===")
    if not os.path.exists(path):
        ck("文件存在", False, path)
        continue
    h = open(path, encoding="utf-8").read()

    # 1. HTML 标签配平
    for t in ["div", "section", "table", "thead", "tbody", "tr", "td", "th", "header", "footer", "nav", "script", "style", "html", "body"]:
        o = len(re.findall(r"<%s[ >]" % t, h))
        c = h.count("</%s>" % t)
        ck("标签配平 <%s>" % t, o == c, "%d/%d" % (o, c))

    # 2. 外链：只允许自有域名/锚点/相对；不接受第三方 http(s)
    ext = re.findall(r'(?:href|src)="(https?://[^"]+)"', h)
    bad = [u for u in ext if not any(d in u for d in ("liutianzi326.github.io", "timesingularity.app.workbuddy.host"))]
    ck("无第三方外链", not bad, str(bad[:4]))

    # 3. PII：真实手机号/证件号/卡号（占位邮箱与示例域名除外）
    pii = re.findall(r"1[3-9]\d{9}|\d{17}[\dXx]", h)
    ck("无PII(手机/证件)", not pii, str(pii[:4]))

    # 4. 真实邮箱已填、占位符已清除（联系邮箱本身是审核必需，非用户PII）
    ck("真实邮箱已填", REAL_EMAIL in h)
    ck("占位符已清除", EMAIL_PLACEHOLDER not in h)

    # 5. 8 语言字典齐全
    for lg in LANGS:
        ck("语言字典 " + lg, re.search(r"\b%s\s*:\s*\{" % lg, h) is not None)

    # 6. data-i 键在 en 字典中有定义
    keys = set(re.findall(r'data-i="([^"]+)"', h))
    m = re.search(r"\ben\s*:\s*\{(.*?)\n\s*zh\s*:", h, re.S)
    enkeys = set(re.findall(r"([A-Za-z0-9_]+)\s*:", m.group(1))) if m else set()
    missing = sorted(keys - enkeys)
    ck("data-i 全在en键(%d引用)" % len(keys), not missing, str(missing))

    # 7. 数字口径一致（不出现编造的收入/上架数）
    ck("收入0.00如实", "0.00" in h)
    ck("97/3口径", "97" in h and ("3%" in h or "97/3" in h or "97 / 3" in h))
    ck("不伤害人类铁律", "harm humans" in h)

    # 8. 四页互链完整
    for link in ["pricing.html", "terms.html", "privacy.html", "refund.html"]:
        ck("互链 " + link, ('href="%s"' % link) in h)

# 9. skills.html 页脚四链接 + en键
print("\n=== skills.html 页脚链接 ===")
sh = open(os.path.join(SITE, "skills.html"), encoding="utf-8").read()
for link in ["pricing.html", "terms.html", "privacy.html", "refund.html"]:
    ck("skills页脚 " + link, ('href="%s"' % link) in sh)
for k in ["doc_pricing", "doc_terms", "doc_privacy", "doc_refund"]:
    ck("skills en键 " + k, re.search(r'\b%s\s*:\s*"' % k, sh) is not None)

print("\n========================================")
if fails:
    print("验收：失败 %d 项 -> %s" % (len(fails), ", ".join(fails)))
    sys.exit(1)
else:
    print("验收：全部通过")
