"""Build editable course slides and experiment charts with python-pptx."""

import json
from pathlib import Path
from statistics import median

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Inches as inch
from pptx.util import Pt

ROOT = Path(__file__).resolve().parents[1] / "docs/course"
market = json.loads((ROOT / "market.json").read_text())
campus = json.loads((ROOT / "campus.json").read_text())
deck = Presentation()
deck.slide_width, deck.slide_height = inch(13.333), inch(7.5)
ink, green, gold, white, paper, muted = "123F38", "147761", "F7C269", "FFFFFF", "F2F6F3", "496961"


def rect(x, y, w, h, color):
    shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, inch(x), inch(y), inch(w), inch(h))
    shape.fill.solid()
    shape.fill.fore_color.rgb = RGBColor.from_string(color)
    shape.line.fill.background()


def text(x, y, w, h, words, size, color=ink, bold=False):
    frame = slide.shapes.add_textbox(inch(x), inch(y), inch(w), inch(h)).text_frame
    frame.word_wrap = True
    frame.auto_size = None
    p = frame.paragraphs[0]
    p.text = words
    p.font.name = "Microsoft YaHei"
    p.font.size = Pt(size)
    p.font.bold = bold
    p.font.color.rgb = RGBColor.from_string(color)


def page(label, title, note):
    global slide
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    rect(0, 0, 13.333, 7.5, paper)
    rect(0, 0, 13.333, 0.1, green)
    text(0.66, 0.4, 10, 0.5, "TJU    /    记忆书架      +      " + label, 14, green, True)
    text(11.9, 0.4, 1, 0.5, f"{len(deck.slides):02}", 15, green, True)
    text(0.64, 1.02, 12.1, 0.9, title, 31, ink, True)
    rect(0.76, 6.5, 11.8, 0.02, "C4D7CE")
    text(0.68, 6.73, 12, 0.6, note, 15, muted)


def cards(items):
    for i, (title, body) in enumerate(items):
        x = 0.75 + 4 * i
        rect(x, 2.22, 3.8, 3.84, white)
        rect(x, 2.22, 3.8, 0.08, green if i != 1 else gold)
        text(x + 0.17, 2.54, 3.3, 0.5, "0" + str(i + 1), 16, green, True)
        text(x + 0.17, 3.2, 3.5, 0.6, title, 21, ink, True)
        text(x + 0.17, 4, 3.35, 1.9, body, 17, muted)


def bars(items, maximum, unit):
    for i, (label, v) in enumerate(items):
        y = 2.4 + 0.92 * i
        text(0.75, y, 3, 0.6, label, 17, ink, True)
        rect(3.88, y + 0.09, 6.55, 0.38, "DDE9E3")
        if v:
            rect(3.88, y + 0.09, 6.55 * v / maximum, 0.38, green)
        text(10.68, y, 2, 0.6, f"{v:g}" + unit, 17, ink, True)


page("课程设计答辩", "", "")
rect(0, 0, 13.333, 7.5, ink)
text(
    0.82,
    0.77,
    10,
    1,
    "TJU     /     AGENTIC RAG                                      课程设计答辩",
    17,
    gold,
    True,
)
text(0.75, 2.2, 12, 1, "记忆书架", 50, white, True)
text(0.83, 3.54, 12, 1.2, "基于 Agentic RAG 与外部长期记忆的校园知识共享与交易系统", 25, white)
rect(0.93, 5.52, 1.2, 0.08, gold)
text(0.83, 5.9, 12, 0.8, "个人笔记  /  知识授权  /  可追溯问答", 18, gold)
page(
    "需求",
    "一份课程笔记，三种使用场景",
    "设计目标是即时更新、按账号授权，并让每次回答都能回到原文。",
)
cards(
    [
        ("私人复习", "笔记留在浏览器。用关键词或本机语义模型搜索，还能生成填空题。"),
        ("知识交易", "作者选择试读片段。买家逐笔支付积分后取得下载与更新授权。"),
        ("联合问答", "把课程记忆与校园公开资料放在同一页面，分别核对出处。"),
    ]
)
page(
    "架构",
    "三个证据标识对应三条数据路径",
    "开启生成时，仅将问题和选中的商品、校园资料发给配置的模型服务。",
)
cards(
    [
        ("L   本机", "IndexedDB 保存私人笔记。浏览器检索、构图并直接展示原文。"),
        ("M   商城", "FastAPI 检查账号、订单、版本和段号，读取数据库中的授权片段。"),
        ("C   校园", "优先匹配公开工具。其余问题经过公开权限过滤与证据重排。"),
    ]
)
page(
    "记忆",
    "同文归并，冲突保留，重要度随时间变化",
    "命中 n 次、距上次 d 天时，强度为 100 × (1 − exp(−n/3)) × 2^(−d/30)。",
)
cards(
    [
        ("同文归并", "规范化后比较正文，合并展示但保留各份资料的版本和段号。"),
        ("冲突提醒", "同一关系出现两个值时提示核对。原文并排展示，由用户判断。"),
        ("命中强化", "强度每 30 天衰减一半，对排序最多加 0.1 分。用户可清除偏好。"),
    ]
)
page("规划", "证据不足时，系统还能做什么？", "来源由用户限定。所有重试均有上限，避免重复调用。")
cards(
    [
        ("先选来源", "按提问范围、书架命中和校园词，选择书架、校园或联合查询。"),
        ("再查一次", "零命中时尝试词表改写。例如将“借书”改为“借阅”后再检索。"),
        ("检查引用", "核对引用编号，异常时展示原文。证据为空时停止生成。"),
    ]
)
page("交易", "订单同时承担结算与长期授权", "管理员可暂停销售和处理举报。暂停销售不撤销已有授权。")
cards(
    [
        ("确认价格", "买家确认当前价格与版本。下架、改价、更新后旧请求会被拒绝。"),
        ("原子结算", "订单和双向积分转移在同一事务完成。唯一约束防止重复购买。"),
        ("后续更新", "新版本自动下架，作者核对后重新发布。已购用户可以更新。"),
    ]
)
page(
    "实验 01",
    "校园基准分层评测，每层 60 例",
    "四层的输入不同。给定候选的重排分数不能代替端到端问答准确率。",
)
bars(
    [
        (label, round(100 * campus[k][metric], 2))
        for label, k, metric in [
            ("检索 Hit@5", "retrieval", "hit_at_5"),
            ("重排 Hit@1", "rerank", "hit_at_1"),
            ("规划准确率", "planner", "accuracy"),
            ("模板事实覆盖", "answer", "fact_coverage"),
        ]
    ],
    100,
    "%",
)
lat = median(row["embedding_and_rank_ms"] for row in market["rows"][1:])
page(
    "实验 02",
    "同一书架，四种检索方式的首位命中数",
    f"12 条合成问题。复查词表与样例有重合。向量缓存后编码与排序中位耗时 {lat:.1f} ms。",
)
bars(
    [
        (label, market["top1_correct"][k])
        for label, k in [
            ("关键词", "keyword"),
            ("纯向量", "vector"),
            ("混合检索", "hybrid"),
            ("关键词与限次复查", "agent"),
        ]
    ],
    12,
    " / 12",
)
page(
    "实验 03",
    "固定本地生成模型，比较答案包含目标词的次数",
    "Qwen2.5-0.5B-Instruct，贪心解码。目标词匹配无法排除额外错误事实。",
)
bars(
    [
        (label, market["model"]["scores"][k]["correct"])
        for label, k in [("无检索", "direct"), ("关键词 RAG", "keyword"), ("加入限次复查", "agent")]
    ],
    12,
    " / 12",
)
page(
    "讨论",
    "看到证据，也要知道证据的边界",
    "下一步使用独立的匿名问题集，逐项检查事实是否有原文支持。",
)
cards(
    [
        ("检索遗漏", "校园前五条仍有 30% 的问题未命中目标片段。需检查别名和分块。"),
        ("规则边界", "图谱和重查依赖有限规则，主题相似、时间不同的说法需要复核。"),
        ("数据边界", "商城需要共享数据库，浏览器明文副本不能远程收回。演示使用积分。"),
    ]
)
deck.save(ROOT / "defense.pptx")
