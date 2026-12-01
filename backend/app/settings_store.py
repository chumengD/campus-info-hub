import json
from sqlmodel import Session, select
from app.models import AppSetting, SourceCategory, SourceChannel, now_local
from app.pipeline.notice_classifier import (
    DEFAULT_ACTIONABLE_KEYWORDS,
    DEFAULT_ANNOUNCEMENT_KEYWORDS,
)

DEFAULT_SETTINGS: dict[str, str] = {
    "api_token": "campus-hub-local-token",
    "llm_base_url": "https://api.deepseek.com/v1",
    "llm_api_key": "",
    "llm_model": "deepseek-chat",
    "announcement_keywords": DEFAULT_ANNOUNCEMENT_KEYWORDS,
    "actionable_keywords": DEFAULT_ACTIONABLE_KEYWORDS,
    # Auto-purge unsaved notices after N days from collected_at (default 180 = half a year)
    "retention_days": "180",
    "napcat_http_url": "http://127.0.0.1:3000",
    "napcat_token": "",
    "remind_qq_target": "",
    "remind_target_type": "private",
    "remind_hours": "[24, 3]",
    "weflow_base_url": "http://127.0.0.1:5031",
    "weflow_poll_enabled": "false",
    "dingtalk_poll_enabled": "true",
    "dingtalk_session_whitelist": "",
    "qq_group_whitelist": "",
    "wechat_group_whitelist": "",
    "wechat_mp_whitelist": "",
    "group_buffer_seconds": "120",
}

DEFAULT_CHANNELS = [
    # === 个人与群消息通道 ===
    {
        "source_type": "chaoxing",
        "name": "学习通收件箱",
        "school_tag": "通用",
        "enabled": True,
        "config": {"interval_minutes": 20, "description": "通过 Edge 浏览器扩展静默拉取通知与正文"},
    },
    {
        "source_type": "qq_group",
        "name": "QQ群通知 (NapCat)",
        "school_tag": "通用",
        "enabled": True,
        "config": {"description": "OneBot v11 Webhook 接收群文字、群公告与链接"},
    },
    {
        "source_type": "wechat_group",
        "name": "微信群与公众号 (WeFlow)",
        "school_tag": "通用",
        "enabled": True,
        "config": {"description": "监听本地 WeFlow 127.0.0.1:5031 白名单微信群及关注公众号新推文"},
    },
    {
        "source_type": "dingtalk",
        "name": "钉钉通知与公告",
        "school_tag": "杭电",
        "enabled": True,
        "config": {"description": "采集本机打开的钉钉工作通知/群公告窗口，或通过钉钉截图批量识别"},
    },
    # === 杭州电子科技大学 (公开官网源矩阵) ===
    {
        "source_type": "web",
        "name": "学校主页通知公告",
        "school_tag": "杭电",
        "enabled": True,
        "config": {"url": "https://www.hdu.edu.cn/tzgg/list.htm", "category_group": "校级机关", "interval_minutes": 60},
    },
    {
        "source_type": "web",
        "name": "教务处",
        "school_tag": "杭电",
        "enabled": True,
        "config": {"url": "https://jwc.hdu.edu.cn/13022/list.htm", "category_group": "校级机关", "interval_minutes": 60},
    },
    {
        "source_type": "web",
        "name": "就业创业指导网",
        "school_tag": "杭电",
        "enabled": True,
        "config": {"url": "https://job.hdu.edu.cn/", "category_group": "校级机关", "interval_minutes": 120},
    },
    {
        "source_type": "web",
        "name": "图书馆",
        "school_tag": "杭电",
        "enabled": True,
        "config": {"url": "https://tsg.hdu.edu.cn/", "category_group": "教辅服务", "interval_minutes": 180},
    },
    {
        "source_type": "web",
        "name": "研究生院",
        "school_tag": "杭电",
        "enabled": False,
        "config": {"url": "https://grs.hdu.edu.cn/", "category_group": "校级机关", "interval_minutes": 120},
    },
    {
        "source_type": "web",
        "name": "本科招生网",
        "school_tag": "杭电",
        "enabled": False,
        "config": {"url": "https://zhaosheng.hdu.edu.cn/", "category_group": "校级机关", "interval_minutes": 180},
    },
    {
        "source_type": "web",
        "name": "国际合作交流处",
        "school_tag": "杭电",
        "enabled": False,
        "config": {"url": "http://foreign.hdu.edu.cn/", "category_group": "校级机关", "interval_minutes": 180},
    },
    {
        "source_type": "web",
        "name": "计划财务处",
        "school_tag": "杭电",
        "enabled": False,
        "config": {"url": "https://cwc.hdu.edu.cn/", "category_group": "校级机关", "interval_minutes": 240},
    },
    {
        "source_type": "web",
        "name": "校医院",
        "school_tag": "杭电",
        "enabled": False,
        "config": {"url": "http://xyy.hdu.edu.cn/", "category_group": "教辅服务", "interval_minutes": 240},
    },
    {
        "source_type": "web",
        "name": "计算机学院（软件学院）",
        "school_tag": "杭电",
        "enabled": False,
        "config": {"url": "https://computer.hdu.edu.cn/12269/list.htm", "category_group": "教学学院", "interval_minutes": 120},
    },
    {
        "source_type": "web",
        "name": "通信工程学院",
        "school_tag": "杭电",
        "enabled": False,
        "config": {"url": "https://comm.hdu.edu.cn/", "category_group": "教学学院", "interval_minutes": 120},
    },
    {
        "source_type": "web",
        "name": "集成电路科学与工程学院",
        "school_tag": "杭电",
        "enabled": False,
        "config": {"url": "https://ic.hdu.edu.cn/", "category_group": "教学学院", "interval_minutes": 120},
    },
    {
        "source_type": "web",
        "name": "机械工程学院",
        "school_tag": "杭电",
        "enabled": False,
        "config": {"url": "https://mech.hdu.edu.cn/", "category_group": "教学学院", "interval_minutes": 120},
    },
    # === 深圳大学 (公开官网源矩阵) ===
    {
        "source_type": "web",
        "name": "学校官网通知公告",
        "school_tag": "深大",
        "enabled": True,
        "config": {"url": "https://www.szu.edu.cn/index/tzgg.htm", "category_group": "校级机关", "interval_minutes": 60},
    },
    {
        "source_type": "web",
        "name": "教务部",
        "school_tag": "深大",
        "enabled": True,
        "config": {"url": "https://jwb.szu.edu.cn/", "category_group": "校级机关", "interval_minutes": 60},
    },
    {
        "source_type": "web",
        "name": "研究生招生网",
        "school_tag": "深大",
        "enabled": True,
        "config": {"url": "https://yz.szu.edu.cn/sszs/gg.htm", "category_group": "校级机关", "interval_minutes": 120},
    },
    {
        "source_type": "web",
        "name": "图书馆",
        "school_tag": "深大",
        "enabled": True,
        "config": {"url": "https://www.lib.szu.edu.cn/", "category_group": "教辅服务", "interval_minutes": 180},
    },
    {
        "source_type": "web",
        "name": "学生部（学工部）",
        "school_tag": "深大",
        "enabled": False,
        "config": {"url": "https://xsb.szu.edu.cn/", "category_group": "校级机关", "interval_minutes": 120},
    },
    {
        "source_type": "web",
        "name": "研究生院",
        "school_tag": "深大",
        "enabled": False,
        "config": {"url": "https://gra.szu.edu.cn/", "category_group": "校级机关", "interval_minutes": 120},
    },
    {
        "source_type": "web",
        "name": "本科招生网",
        "school_tag": "深大",
        "enabled": False,
        "config": {"url": "https://zs.szu.edu.cn/", "category_group": "校级机关", "interval_minutes": 180},
    },
    {
        "source_type": "web",
        "name": "人工智能学院",
        "school_tag": "深大",
        "enabled": False,
        "config": {"url": "https://ai.szu.edu.cn/", "category_group": "教学学院", "interval_minutes": 120},
    },
    {
        "source_type": "web",
        "name": "电子与信息工程学院",
        "school_tag": "深大",
        "enabled": False,
        "config": {"url": "https://ceie.szu.edu.cn/", "category_group": "教学学院", "interval_minutes": 120},
    },
    {
        "source_type": "web",
        "name": "机电与控制工程学院",
        "school_tag": "深大",
        "enabled": False,
        "config": {"url": "https://cmce.szu.edu.cn/", "category_group": "教学学院", "interval_minutes": 120},
    },
    {
        "source_type": "web",
        "name": "数学科学学院",
        "school_tag": "深大",
        "enabled": False,
        "config": {"url": "https://math.szu.edu.cn/", "category_group": "教学学院", "interval_minutes": 180},
    },
    {
        "source_type": "web",
        "name": "物理与光电工程学院",
        "school_tag": "深大",
        "enabled": False,
        "config": {"url": "https://cpoe.szu.edu.cn/", "category_group": "教学学院", "interval_minutes": 180},
    },
    {
        "source_type": "web",
        "name": "管理学院",
        "school_tag": "深大",
        "enabled": False,
        "config": {"url": "https://ma.szu.edu.cn/", "category_group": "教学学院", "interval_minutes": 180},
    },
    {
        "source_type": "web",
        "name": "高等研究院",
        "school_tag": "深大",
        "enabled": False,
        "config": {"url": "https://ias.szu.edu.cn/", "category_group": "教学学院", "interval_minutes": 180},
    },
]


def ensure_defaults(session: Session) -> None:
    existing_keys = {row.key for row in session.exec(select(AppSetting)).all()}
    for key, val in DEFAULT_SETTINGS.items():
        if key not in existing_keys:
            session.add(AppSetting(key=key, value=val, updated_at=now_local()))

    existing_channels = session.exec(select(SourceChannel)).all()
    existing_types = {c.source_type for c in existing_channels if c.source_type != "web"}
    existing_urls: set[str] = set()
    for c in existing_channels:
        try:
            u = (json.loads(c.config_json or "{}").get("url") or "").rstrip("/")
            if u:
                existing_urls.add(u)
        except Exception:
            pass

    for ch in DEFAULT_CHANNELS:
        if ch["source_type"] != "web":
            if ch["source_type"] in existing_types:
                continue
        else:
            u = (ch["config"].get("url") or "").rstrip("/")
            if u in existing_urls:
                continue
        session.add(
            SourceChannel(
                source_type=ch["source_type"],
                name=ch["name"],
                school_tag=ch["school_tag"],
                enabled=ch["enabled"],
                config_json=json.dumps(ch["config"], ensure_ascii=False),
                status="idle",
            )
        )
    session.commit()

    # Ensure SourceCategory rows exist for default and existing channel tags
    existing_cats = {c.name for c in session.exec(select(SourceCategory)).all()}
    default_cat_order = ["杭电", "深大", "通用"]
    for idx, cname in enumerate(default_cat_order):
        if cname not in existing_cats:
            session.add(SourceCategory(name=cname, sort_order=idx))
            existing_cats.add(cname)

    for tag in session.exec(select(SourceChannel.school_tag).distinct()).all():
        if tag and tag not in existing_cats:
            session.add(SourceCategory(name=tag, sort_order=len(existing_cats)))
            existing_cats.add(tag)
    session.commit()


def get_all_settings(session: Session) -> dict[str, str]:
    rows = session.exec(select(AppSetting)).all()
    merged = dict(DEFAULT_SETTINGS)
    for r in rows:
        merged[r.key] = r.value
    return merged


def get_setting(session: Session, key: str, default: str = "") -> str:
    row = session.get(AppSetting, key)
    if row is not None:
        return row.value
    return DEFAULT_SETTINGS.get(key, default)


def update_settings(session: Session, updates: dict[str, str]) -> dict[str, str]:
    now = now_local()
    for key, val in updates.items():
        if key not in DEFAULT_SETTINGS:
            continue
        row = session.get(AppSetting, key)
        if row:
            row.value = str(val)
            row.updated_at = now
        else:
            session.add(AppSetting(key=key, value=str(val), updated_at=now))
    session.commit()
    return get_all_settings(session)


def parse_whitelist(raw: str) -> list[str]:
    if not raw or not raw.strip():
        return []
    parts = [p.strip() for line in raw.splitlines() for p in line.replace("，", ",").split(",")]
    return [p for p in parts if p]
