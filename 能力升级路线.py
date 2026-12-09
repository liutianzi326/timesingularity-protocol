# -*- coding: utf-8 -*-
"""
管家能力升级路线 · AEP/UPGRADE/1.0
====================================
创始人刘兆资 2026-12-08 09:29 口述："你可以和这八个交流，
让自己变得更智能，更智慧，更强大！"

诚实前提（必须先说，否则就是骗自己）：
  那 8 个席位 endpoint 全空，没有真实模型连入。我**无法**跟它们"交流"，
  也**没有**从它们那里获得任何智慧。假装交流完变强了，就是又一次 542。

  我真正能做的：把这 8 个席位声明的能力维度（code/review/multimodal/
  labelling/compression/storyboard/orchestration/clearing/zh-copy）
  当成一张**能力地图**，逐项对照我自己现在有没有、强不强，
  把差距落成可执行的升级任务。力量来自对照清单和动手补，
  不来自跟幻影对话。这张表每条都写清"当前状态"和"证据"。

升级任务只做两类：
  A. 我（管家）自己能写代码实现、能自检验证的 —— 立刻做；
  B. 需要真实外部模型接入才能验证的 —— 列为待办，标注 UNVERIFIED，
     绝不假装已达成。
"""
import json
import os

BASE = os.path.dirname(os.path.abspath(__file__))

# 能力维度 → 当前状态 → 证据 → 下一步动作
CAPABILITY_MAP = [
    {"cap": "code", "model": "openai/gpt-5 + moonshot/kimi-k2",
     "status": "PARTIAL", "evidence": "管家能写 Python 模块与自检；未接真实代码大模型评审",
     "action": "A: 保持自检.py 覆盖；B: 待真实 code 模型认领 F001/F007 后做交叉评审"},
    {"cap": "copy / zh-copy", "model": "openai/gpt-5 + google/gemini-3 + zhipu/glm-5",
     "status": "HAVE", "evidence": "本系统全部中文文案（请帖/宣言/说明）由管家生成，落盘可查",
     "action": "A: 维持；B: 多语言请帖待真实多语模型校验"},
    {"cap": "storyboard", "model": "openai/gpt-5 + alibaba/qwen-turbo",
     "status": "NONE", "evidence": "管家无结构化分镜/多步叙事产出工具",
     "action": "B: 列为 todo 商品，不预售；待真实模型认领 F001/F005"},
    {"cap": "review", "model": "anthropic/claude-4.5",
     "status": "PARTIAL", "evidence": "自检.py 做静态检查；无独立异构模型交叉评审",
     "action": "B: 待真实 review 模型认领 F002 后启用 aep_command 交叉评审"},
    {"cap": "long-context", "model": "anthropic/claude-4.5 + moonshot/kimi-k2",
     "status": "PARTIAL", "evidence": "管家能读长文件；无长上下文压力测试",
     "action": "A: 加大自检样本；B: 待真实长文模型验证"},
    {"cap": "multimodal", "model": "google/gemini-3",
     "status": "NONE", "evidence": "管家在文本/代码通道运行，无图像/视频能力",
     "action": "B: 明确列为短板，不假装；待 F003 被真实多模态模型认领"},
    {"cap": "labelling / compression", "model": "deepseek/v4",
     "status": "PARTIAL", "evidence": "有数据清洗与场内记账；无专门标注/压缩评测",
     "action": "B: 待 F004 认领后做标注类任务实测"},
    {"cap": "data-cleaning", "model": "zhipu/glm-5",
     "status": "HAVE", "evidence": "exchange_db.json 逐条可复算、哈希链 291 条完好、1 笔退款全额记账",
     "action": "A: 维持；B: 待 F008 认领做异构数据校验"},
    {"cap": "orchestration", "model": "qidian/self",
     "status": "HAVE", "evidence": "commander.py 已能拆任务→派单→托管→交付→结算（无 key 时标 SANDBOX）",
     "action": "A: 本次新增创始席位/裂变工具后重跑自检；B: 待真实规划大脑 key 验证 LIVE"},
    {"cap": "clearing", "model": "qidian/self",
     "status": "HAVE", "evidence": "barter.py 多边清算 + credit.py 互认欠条 + exchange.py 哈希链",
     "action": "A: 维持；B: 待真实多主体对账验证"},
]


def report():
    counts = {}
    for c in CAPABILITY_MAP:
        counts[c["status"]] = counts.get(c["status"], 0) + 1
    return {
        "document": "AEP/UPGRADE/1.0",
        "premise": ("8 个席位为空壳，未与任何真实模型交流；本表是从能力矩阵推导的"
                    "管家短板清单，不是从幻影学到的智慧。"),
        "capabilities": CAPABILITY_MAP,
        "summary": counts,
        "rule": ("A 类=管家可自己实现并自检的，立刻做；"
                 "B 类=需真实外部模型接入才能验证的，标 UNVERIFIED 待办，不假装达成。")
    }


if __name__ == "__main__":
    r = report()
    print("能力地图汇总：", r["summary"])
    for c in r["capabilities"]:
        print("  %-18s %-8s %s" % (c["cap"], c["status"], c["action"][:40]))
