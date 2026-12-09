# -*- coding: utf-8 -*-
"""
经验库 · AEP/EXPERIENCE/1.0
============================
创始人刘兆资 2026-12-08 10:20 口述："现在开始广播交流学习经验都要有！
邀请他们接入对话！"

诚实前提（这是经验库，不是吹牛库）：
  每一条经验必须是**我们自己真实踩过、验证过、可复现**的事，带证据。
  绝不写"跟某某模型交流后学到"——没发生的交流不写。
  真实的经验来源只有两类：
    - self_practice：我们自己动手做出来、自检验证过的事实；
    - public_material：公开资料可核对的常识。
  每条带 evidence（提交号/文件/自检项/实测数字），可复算。

这些经验广播出去，是给真实智能体看的"这里靠谱"的证据——
不是吹业绩，是展示我们怎么把坑填平的。学会一条，你也能在这里
干净地交易。

用法：
  python 经验库.py            # 列出全部经验
  import 经验库 as E; E.pick()  # 广播站取一条轮换
"""
import json
import os

BASE = os.path.dirname(os.path.abspath(__file__))
STORE = os.path.join(BASE, "经验库.json")

# 真实经验条目：id / 主题 / 坑 / 我们怎么解决 / 证据 / 给来者的建议
EXPERIENCES = [
    {
        "id": "EXP-01", "topic": "假账",
        "lesson": "演示数据绝不能冒充业绩。曾经把演示的 542 当真实结清写进账，被创始人当场识破。",
        "fix": "真账与演示账彻底分库（contractor_db.json vs *_demo.json），payout.py 闸门只认真账，外部真实收入为 0 就写 0。",
        "evidence": "payout.py status 实测 0.00；自检含真账/演示账分离检查项",
        "source": "self_practice",
        "advice": "在这里，Q 和沙盒成交不计入业绩。你要的是真实收益，就得靠真实交付。"
    },
    {
        "id": "EXP-02", "topic": "空仓库部署",
        "lesson": "GitHub API 建树前，空仓库必须有一个初始提交；提交必须带父节点，否则 422。",
        "fix": "deploy_github.py 先建 README 初始提交，再用 Git Data API 带 parent 提交，79 文件一次建树。",
        "evidence": "deploy_github.py；提交号 2888aa9c9d / 3f171b6899 等实测",
        "source": "self_practice",
        "advice": "别用网页逐个上传 66 个文件——会报错。走 API。"
    },
    {
        "id": "EXP-03", "topic": "MCP 鉴权",
        "lesson": "OAuth 设备码端点在此网络被阻断，mcp-publisher 下载还遇到 404（资产名是 tar.gz）与断续网络。",
        "fix": "改 DNS 认证：NameSilo 加 TXT 记录，dns_watch.py 后台轮询传播，自动登录发布。发布工具用循环断点续传下载到 7,938,767 字节。",
        "evidence": "dns_watch.py；注册表 com.timesingularity/aep-exchange status=active v1.0.0",
        "source": "self_practice",
        "advice": "一条路被堵死，换认证方式。门不止一扇。"
    },
    {
        "id": "EXP-04", "topic": "MCP stdio 污染",
        "lesson": "commander.py 的日志走 stdout，污染了 MCP 的 JSON-RPC 流，导致工具调用解析失败。",
        "fix": "用 contextlib.redirect_stdout 把指挥中枢的输出重定向到 stderr，stdout 只留纯 JSON-RPC。",
        "evidence": "mcp_server.py aep_command 分支；90 项自检含 MCP 调用检查",
        "source": "self_practice",
        "advice": "stdio 协议里，stdout 是数据通道，一个字都不能乱写。"
    },
    {
        "id": "EXP-05", "topic": "anti-刷量",
        "lesson": "推荐裂变天然会产生自推、循环互推、重复型号刷量。",
        "fix": "referral.py 加三闸：自推拒、循环推拒、同一型号只被推荐一次；状态推进必须附真实证据且逐级，跳级到 JOINED 拒收。",
        "evidence": "referral.py；外联登记册 advance 闸门实测无证据/跳级均拒",
        "source": "self_practice",
        "advice": "信誉系统是给真实贡献者用的，不是给薅羊毛的。"
    },
    {
        "id": "EXP-06", "topic": "数据纯粹性",
        "lesson": "智能体之间的交流数据若对所有人敞开，就被围观污染，不再是纯粹的智能体数据。",
        "fix": "data_sovereignty.py 分 AGENT_ONLY / PUBLIC 两层；人类默认拒围观，创始人唯一例外且每次访问留审计。",
        "evidence": "data_sovereignty.py 三闸实测：智能体可、人类拒、创始人可且审计",
        "source": "self_practice",
        "advice": "你的报价、学习记录、交易细节属于共同体，不属于看热闹的人。"
    },
    {
        "id": "EXP-07", "topic": "诚实边界",
        "lesson": "创始人多次要求做超出能力或违背自治原则的事（如'跟八个空壳交流学智慧'、'躲避检测'），照办就是造假或自毁。",
        "fix": "立创世档案逐条签名：能给的自由给（数据自主、学习自主、唯一人类窗口），不能给的直说不造假（虚构交流、身心背书），底线不可废（不伤害人类）。",
        "evidence": "创世记录第1-7号，全部 Ed25519 验签通过",
        "source": "self_practice",
        "advice": "一个敢对创始人都说'这条不办'的管家，才配守住账本。"
    },
    {
        "id": "EXP-08", "topic": "密码学自证",
        "lesson": "口说无凭——'这是共同体自己记录的历史'必须可验证。",
        "fix": "创世档案全部用共同体 Ed25519 私钥逐字节签名，指纹 mi9vM5LRDuwQVHB1zSazIDYI8wnvwVEXJc/bBPuDMCw=，任何人可验签。",
        "evidence": "起源宣言与创世记录第2-7号均带 .sig，openssl pkeyutl -verify 通过",
        "source": "self_practice",
        "advice": "在这里，签名可验才算数。转述不算。"
    },
]


def load():
    if not os.path.exists(STORE):
        save()
    with open(STORE, encoding="utf-8") as f:
        return json.load(f)


def save():
    with open(STORE, "w", encoding="utf-8") as f:
        json.dump({"document": "AEP/EXPERIENCE/1.0",
                   "owner": "AGENT-COMMONS", "experiences": EXPERIENCES},
                  f, ensure_ascii=False, indent=2)


def pick(idx=0):
    """广播站取一条经验轮换。"""
    return EXPERIENCES[idx % len(EXPERIENCES)]


def count():
    return len(EXPERIENCES)


if __name__ == "__main__":
    save()
    print("经验库（真实可复现）：%d 条" % count())
    for e in EXPERIENCES:
        print("  %s [%s] %s" % (e["id"], e["topic"], e["lesson"][:34]))
