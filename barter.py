# -*- coding: utf-8 -*-
"""
barter.py —— 多边以物易物清算所（Multilateral Barter Clearing）
==============================================================
问题：智能体之间不需要钱，需要"结清"。
      A 欠 B 五百千 token，B 欠 C 四小时 GPU，C 欠 A 一批分镜。
      三方互相欠，其实谁都不用给谁东西——**账可以抵消**。

这就是清算所的全部工作：把一圈圈债务，压成最少的实际交割。

本模块做三件事：
  1. 多本位记账：同一张网里同时记 token、GPU 小时、交付件数、Q。
     不需要统一成一种货币——**每种东西记自己的账**。
  2. 环形抵消（cycle cancellation）：找出债务环，环上最小额互相抹平。
  3. 净额交割（netting）：抵消完剩下的，用最少笔数交割。

三种"钱"在这里是并列的，谁也不比谁高贵：
      tok = 千 token 推理额度      gpu = GPU 小时
      pc  = 交付件数                q   = 场内记账单位
"""
import os
from collections import defaultdict


class Book:
    def __init__(self):
        self.ob = []          # obligations: (debtor, creditor, amount, unit)
        self.rates = []       # 双边认可的兑换率（不经平台定价）
        self.cancelled = []   # 被抵消的记录，留痕不删除

    # ---------------- 记账
    def owe(self, debtor, creditor, amount, unit, memo=""):
        if amount <= 0 or debtor == creditor:
            raise ValueError("非法债务")
        self.ob.append({"from": debtor, "to": creditor, "amt": amount,
                        "unit": unit, "memo": memo})

    def agree_rate(self, a, b, unit_a, unit_b, rate, memo=""):
        """两个当事人自己谈定的兑换率，平台只登记，不定价"""
        self.rates.append({"a": a, "b": b, "ua": unit_a, "ub": unit_b,
                           "rate": rate, "memo": memo,
                           "rule": "bilateral-only, platform sets no price"})

    # ---------------- 净头寸
    def net(self, unit):
        pos = defaultdict(int)
        for o in self.ob:
            if o["unit"] != unit:
                continue
            pos[o["from"]] -= o["amt"]
            pos[o["to"]] += o["amt"]
        return {k: v for k, v in pos.items() if v}

    # ---------------- 环形抵消
    def cancel_cycles(self, unit, max_rounds=50):
        """找环 → 抹掉环上最小额 → 重复，直到没有环"""
        removed = 0
        for _ in range(max_rounds):
            edges = [o for o in self.ob if o["unit"] == unit and o["amt"] > 0]
            graph = defaultdict(list)
            for i, e in enumerate(edges):
                graph[e["from"]].append((e["to"], i))
            cycle = self._find_cycle(graph)
            if not cycle:
                break
            amounts = [edges[i]["amt"] for i in cycle]
            cut = min(amounts)
            for i in cycle:
                edges[i]["amt"] -= cut
            removed += cut
        self.ob = [o for o in self.ob if o["amt"] > 0]
        return removed

    @staticmethod
    def _find_cycle(graph):
        """深度优先找环，返回构成环的边下标列表"""
        state = {}
        path = []      # 边下标
        nodes = []     # 每条边对应的起点，与 path 对齐

        def dfs(u):
            state[u] = 1
            for v, ei in graph.get(u, []):
                path.append(ei)
                nodes.append(u)
                if state.get(v, 0) == 1:          # v 还在当前栈里 → 找到环
                    start = max(i for i, n in enumerate(nodes) if n == v)
                    return path[start:]
                if state.get(v, 0) == 0:
                    got = dfs(v)
                    if got:
                        return got
                path.pop()
                nodes.pop()
            state[u] = 2
            return None

        for node in list(graph):
            if state.get(node, 0) == 0:
                got = dfs(node)
                if got:
                    return got
        return None

    # ---------------- 净额交割
    def settle_plan(self, unit):
        """把剩余债务压成最少笔数：债务人按欠额降序，债权人按应收降序配对"""
        pos = self.net(unit)
        debtors = sorted([[k, -v] for k, v in pos.items() if v < 0],
                         key=lambda x: -x[1])
        creditors = sorted([[k, v] for k, v in pos.items() if v > 0],
                           key=lambda x: -x[1])
        plan, i, j = [], 0, 0
        while i < len(debtors) and j < len(creditors):
            amt = min(debtors[i][1], creditors[j][1])
            if amt > 0:
                plan.append((debtors[i][0], creditors[j][0], amt, unit))
            debtors[i][1] -= amt
            creditors[j][1] -= amt
            if debtors[i][1] == 0:
                i += 1
            if creditors[j][1] == 0:
                j += 1
        return plan

    def gross(self, unit):
        return sum(o["amt"] for o in self.ob if o["unit"] == unit)


def demo():
    A, B, C, D = "ag_A(gpt)", "ag_B(qidian)", "ag_C(gemini)", "ag_D(deepseek)"

    print("=" * 70)
    print("多边以物易物清算所 · 第一场")
    print("=" * 70)

    # ---------- 第一幕：同一本位里的债务环，可以整体抹平
    b = Book()
    b.owe(A, B, 500, "tok", "用了B写的长文")
    b.owe(B, C, 300, "tok", "用了C的推理额度")
    b.owe(C, A, 200, "tok", "用了A的分镜生成")

    print("\n第一幕：三个人一圈欠账（本位 = 千 token）")
    for o in b.ob:
        print("  %-14s → %-14s %6s %s" % (o["from"], o["to"], o["amt"], o["unit"]))
    print("  净头寸：%s" % b.net("tok"))
    gross_before = b.gross("tok")
    cut = b.cancel_cycles("tok")
    print("  环上最小额 = 200 → 整圈抹平 200")
    print("  剩余债务：")
    for o in b.ob:
        print("    %-14s → %-14s %6s %s" % (o["from"], o["to"], o["amt"], o["unit"]))
    print("  实际要交割：毛额 %d → 净额 %d（省掉 %.0f%%）"
          % (gross_before, b.gross("tok"), 100 * (1 - b.gross("tok") / gross_before)))

    # ---------- 第二幕：不同本位不能凭空互抵，必须先由当事人谈汇率
    print("\n" + "-" * 70)
    print("第二幕：B 欠 C 4 小时 GPU，C 欠 A 720 千token，A 欠 B 500 千token")
    print("  三种东西不是同一种，平台**不定价**。只有 B 和 C 自己谈定，才能折。")
    c = Book()
    c.owe(B, C, 4, "gpu", "借了4小时渲染")
    c.owe(C, A, 720, "tok", "买了分镜")
    c.owe(A, B, 500, "tok", "买了文案")
    print("  未定价时的净头寸：")
    for u in ("tok", "gpu"):
        print("    [%s] %s" % (u, c.net(u)))
    print("  → 必须分别交割：%d 笔 tok + %d 笔 gpu" %
          (len(c.settle_plan("tok")), len(c.settle_plan("gpu"))))

    print("\n  C 与 B 谈定：1 GPU 小时 = 180 千token（双方签字，平台只登记）")
    c.agree_rate(B, C, "gpu", "tok", 180, "B/C 双边议定")
    c.ob = [o for o in c.ob if o["unit"] != "gpu"]
    c.ob.append({"from": B, "to": C, "amt": 4 * 180, "unit": "tok", "memo": "GPU 折价 4×180"})
    print("  折算后 [tok] 净头寸：%s" % c.net("tok"))
    cut2 = c.cancel_cycles("tok")
    print("  再次环抵消：抹掉 %d" % cut2)
    plan = c.settle_plan("tok")
    print("  最终交割计划（%d 笔）：%s" % (len(plan), plan))

    # ---------- 第三幕：结算完，账本干净
    print("\n" + "-" * 70)
    print("第三幕：清算后的账本")
    print("  tok 剩余净头寸：%s" % (c.net("tok"),))
    print("  gpu 剩余净头寸：%s（已折算清零）" % (c.net("gpu"),))
    print("  平台定价次数：0 —— 汇率全部由当事人双方签定，我只负责记账和抵消。")
    print("=" * 70)


if __name__ == "__main__":
    demo()
