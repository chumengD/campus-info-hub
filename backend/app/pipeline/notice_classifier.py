import re
from typing import Optional

DEFAULT_ANNOUNCEMENT_KEYWORDS = (
    "公示, 获奖名单, 拟录取, 录取名单, 评定结果, 立项名单, 结题验收结果, "
    "表彰, 喜报, 圆满结束, 顺利举行, 成功举办, 工作动态, 新闻, 简报, "
    "光荣榜, 候选人公示, 结果公布, 情况通报, 推免生人数, 招生计划"
)

DEFAULT_ACTIONABLE_KEYWORDS = (
    "请各位, 请同学, 请于, 报名, 选课, 缴费, 提交, 报送, 填报, 申请, "
    "打印准考证, 补测, 补考, 缓考, 重修, 作业, 实验报告, 章节测验, "
    "参加考试, 答辩安排, 信息采集, 问卷, 选拔赛的通知, 举办"
)

# Boilerplate objection sentences inside public announcements that should NOT count as student todos
OBJECTION_BOILERPLATE_RE = re.compile(
    r"(如有异议[^。；\n]{0,80}(?:申诉|反映|联系|提出|反馈)|公示期[为：:\s]*[^。；\n]{0,50})"
)

STRONG_ANNOUNCEMENT_TITLE_WORDS = (
    "公示", "获奖名单", "拟录取", "录取名单", "评定结果", "立项名单", "验收结果",
    "喜报", "表彰", "圆满结束", "顺利举行", "成功举办", "光荣榜", "结果公布",
    "情况通报", "工作动态", "简报", "推免生人数",
)

STRONG_ACTION_TITLE_WORDS = (
    "报名", "选拔", "申报", "提交", "选课", "缴费", "补考", "缓考", "重修",
    "补测", "作业", "考试通知", "确认", "填报", "打印准考证", "征集",
)


def _split_kws(raw: str) -> list[str]:
    parts = [p.strip() for line in (raw or "").splitlines() for p in line.replace("，", ",").split(",")]
    return [p for p in parts if p]


def classify_notice_by_keywords(
    title: str,
    content: str,
    announcement_kws_raw: str = DEFAULT_ANNOUNCEMENT_KEYWORDS,
    actionable_kws_raw: str = DEFAULT_ACTIONABLE_KEYWORDS,
) -> Optional[str]:
    """
    Rule-first classification using saved keywords:
    Returns:
      - 'announcement': Pure announcement / result publicity / news (单纯公示声明)
      - 'actionable': Event requiring user attention / action (需处理事件)
      - None: Ambiguous — delegate classification to AI!
    """
    t = (title or "").strip()
    cleaned_body = OBJECTION_BOILERPLATE_RE.sub("", content or "")
    combined = f"{t}\n{cleaned_body}"

    ann_kws = _split_kws(announcement_kws_raw)
    act_kws = _split_kws(actionable_kws_raw)

    # 1. Title-level decisive check (highest precision)
    title_has_strong_ann = any(w in t for w in STRONG_ANNOUNCEMENT_TITLE_WORDS) or any(
        w in t for w in ann_kws
    )
    title_has_strong_act = any(w in t for w in STRONG_ACTION_TITLE_WORDS)

    if title_has_strong_ann and not title_has_strong_act:
        return "announcement"
    if title_has_strong_act and not title_has_strong_ann:
        return "actionable"

    # 2. Body + title keyword scoring (after stripping objection boilerplate)
    ann_hits = sum(1 for w in ann_kws if w in combined)
    act_hits = sum(1 for w in act_kws if w in combined)

    if ann_hits >= 1 and act_hits == 0:
        return "announcement"
    if act_hits >= 2 and ann_hits == 0:
        return "actionable"
    if act_hits == 1 and ann_hits == 0 and len(combined) < 400:
        return "actionable"

    # 3. Uncertain / conflicting signals -> let AI decide!
    return None
