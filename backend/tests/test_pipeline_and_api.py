import os
import tempfile
from pathlib import Path
import pytest

# Configure isolated temp SQLite DB before importing app
_tmp_dir = tempfile.mkdtemp(prefix="campus_hub_test_")
os.environ["CAMPUS_HUB_DB_PATH"] = str(Path(_tmp_dir) / "test.db")
os.environ["CAMPUS_HUB_DISABLE_SCHEDULER"] = "1"

from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402
from app.collectors.web_scraper import extract_article_detail, extract_list_links  # noqa: E402

TOKEN_HEADERS = {"X-API-Token": "campus-hub-local-token"}


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_health_and_seeded_sources(client: TestClient):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"

    sources_resp = client.get("/api/sources")
    assert sources_resp.status_code == 200
    items = sources_resp.json()["items"]
    assert len(items) >= 25
    names = [s["name"] for s in items]
    assert any("学习通" in n for n in names)
    assert sum(1 for s in items if s["school_tag"] == "杭电") >= 12
    assert sum(1 for s in items if s["school_tag"] == "深大") >= 12


def test_legacy_message_categories_migrate_once(tmp_path):
    from sqlmodel import Session, SQLModel, select
    from app.database import build_engine, init_db
    from app.models import NoticeCard, RawMessage, SourceChannel

    engine = build_engine(tmp_path / "legacy.db")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        for kind, name, tag in (
            ("chaoxing", "学习通收件箱", "杭电"),
            ("qq_group", "QQ群通知 (NapCat)", "杭电"),
            ("qq_group", "学院群", "杭电"),
            ("web", "教务处", "杭电"),
        ):
            channel = SourceChannel(source_type=kind, name=name, school_tag=tag)
            session.add(channel)
            session.flush()
            raw = RawMessage(source_type=kind, external_id=name, raw_content=name)
            session.add(raw)
            session.flush()
            session.add(NoticeCard(
                raw_message_id=raw.id, source_type=kind, title=name, summary=name,
                channel_id=channel.id, school_tag=tag,
            ))
        session.commit()

    init_db(engine)
    with Session(engine) as session:
        expected = {"学习通收件箱": "通用", "QQ群通知 (NapCat)": "通用", "学院群": "杭电", "教务处": "杭电"}
        channels = session.exec(select(SourceChannel)).all()
        assert {ch.name: ch.school_tag for ch in channels} == expected
        assert {c.title: c.school_tag for c in session.exec(select(NoticeCard))} == expected
        channel = next(ch for ch in channels if ch.source_type == "chaoxing")
        channel.school_tag = "杭电"
        session.commit()

    init_db(engine)
    with Session(engine) as session:
        assert session.exec(select(SourceChannel).where(SourceChannel.source_type == "chaoxing")).one().school_tag == "杭电"
    engine.dispose()


def test_manual_ingest_and_deadline_extraction(client: TestClient):
    resp = client.post(
        "/api/ingest/manual",
        json={
            "title": "关于提交2026年秋季学期《大学物理2》实验报告的通知",
            "content": "请2024级本科生于2026年11月25日晚上20:00前将实验报告PDF提交至学习通系统，逾期系统关闭。",
            "school_tag": "杭电",
            "source_name": "杭电-理学院通知",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "created"
    card_id = data["card_id"]

    detail = client.get(f"/api/cards/{card_id}").json()
    assert detail["notice_type"] == "actionable"
    assert detail["category"] == "作业"
    assert detail["primary_deadline"] == "2026-11-25T20:00:00"
    assert detail["published_at"] is None
    assert detail["collected_at"] is not None
    assert detail["raw_message"]["raw_content"].startswith("请2024级本科生")


def test_keyword_announcement_vs_actionable_and_distinct_competitions(client: TestClient):
    # 1. Award announcement with boilerplate objection deadline -> must be 'announcement' with NO student DDL
    ann1 = client.post(
        "/api/ingest/manual",
        json={
            "title": "2026年杭州电子科技大学第十四届大学生力学竞赛获奖名单公示",
            "content": "现将获奖名单予以公示，公示期为2026年11月17日至11月23日。如有异议，请于11月23日前向教务处提出申诉。",
            "school_tag": "杭电",
            "source_name": "杭电-教务处",
        },
    ).json()
    card1 = client.get(f"/api/cards/{ann1['card_id']}").json()
    assert card1["notice_type"] == "announcement"
    assert card1["primary_deadline"] is None

    # 2. A DIFFERENT competition award announcement -> must NOT falsely match card1 as duplicate or update!
    ann2 = client.post(
        "/api/ingest/manual",
        json={
            "title": "2026年杭州电子科技大学第十九届大学生财会信息化竞赛获奖名单公示",
            "content": "现将获奖名单予以公示，如有异议请于11月25日前反馈。",
            "school_tag": "杭电",
            "source_name": "杭电-教务处",
        },
    ).json()
    assert ann2["relations_found"] == 0
    card2 = client.get(f"/api/cards/{ann2['card_id']}").json()
    assert card2["notice_type"] == "announcement"


def test_conservative_duplicate_and_update_relations(client: TestClient):
    # 1. Cross-channel repost -> should NOT merge silently, should create duplicate_candidate
    dup_resp = client.post(
        "/api/ingest/manual",
        json={
            "title": "转发：提交2026年秋季学期《大学物理2》实验报告通知",
            "content": "各位同学注意，请2024级本科生于2026年11月25日晚上20:00前将大学物理2实验报告PDF提交至学习通系统。",
            "school_tag": "杭电",
            "source_name": "24级物理课程群",
        },
    )
    assert dup_resp.status_code == 200
    assert dup_resp.json()["status"] == "created"
    assert dup_resp.json()["relations_found"] >= 1

    # 2. Deadline extension notice -> should create update_candidate
    upd_resp = client.post(
        "/api/ingest/manual",
        json={
            "title": "补充通知：《大学物理2》实验报告截止时间延期",
            "content": "接任课老师通知，《大学物理2》实验报告提交截止时间推迟至2026年11月28日23:59前提交。",
            "school_tag": "杭电",
            "source_name": "24级物理课程群",
        },
    )
    assert upd_resp.status_code == 200
    upd_data = upd_resp.json()
    assert upd_data["status"] == "created"
    assert upd_data["relations_found"] >= 1

    # Verify all cards remain visible on the main board (zero silent hiding!)
    cards = client.get("/api/cards?view=all").json()["items"]
    assert len(cards) >= 3
    upd_card = client.get(f"/api/cards/{upd_data['card_id']}").json()
    rel_types = [r["relation_type"] for r in upd_card["relations"]]
    assert "update_candidate" in rel_types

    # Test resolving update_candidate -> applies updated deadline to original card
    update_rel = next(r for r in upd_card["relations"] if r["relation_type"] == "update_candidate")
    res_resp = client.post(
        f"/api/cards/relations/{update_rel['id']}/resolve",
        json={"action": "apply_update"},
    )
    assert res_resp.status_code == 200
    peer_id = update_rel["peer_card"]["id"]
    updated_peer = client.get(f"/api/cards/{peer_id}").json()
    assert updated_peer["primary_deadline"] == "2026-11-28T23:59:00"


def test_chaoxing_extension_protocol(client: TestClient):
    # Auth check without token should fail
    unauth = client.post("/api/ingest/chaoxing/check-ids", json={"ids": ["cx_1001"]})
    assert unauth.status_code == 401

    chk = client.post(
        "/api/ingest/chaoxing/check-ids",
        headers=TOKEN_HEADERS,
        json={"ids": ["cx_1001", "cx_1002"]},
    )
    assert chk.status_code == 200
    assert chk.json()["missing_ids"] == ["cx_1001", "cx_1002"]

    batch = client.post(
        "/api/ingest/chaoxing/batch",
        headers=TOKEN_HEADERS,
        json={
            "items": [
                {
                    "external_id": "cx_1001",
                    "title": "作业通知",
                    "content": "作业：《大学物理2（波动光学、近代物理）》A08_狭义相对论时空观（计算题），请在 2026-11-22 23:00 前完成提交。",
                    "sender_name": "学习通知",
                    "source_url": "https://i.mooc.chaoxing.com/space/index",
                    "published_at": "2026-11-18 12:30:00",
                }
            ]
        },
    )
    assert batch.status_code == 200
    assert batch.json()["created"] == 1

    # Re-check IDs -> cx_1001 is no longer missing
    chk2 = client.post(
        "/api/ingest/chaoxing/check-ids",
        headers=TOKEN_HEADERS,
        json={"ids": ["cx_1001", "cx_1002"]},
    )
    assert chk2.json()["missing_ids"] == ["cx_1002"]


def test_napcat_onebot_and_weflow_group_filtering(client: TestClient):
    # 1. Pure chatter "收到" should be rejected by pre-filter
    chatter = client.post(
        "/api/ingest/onebot?flush_now=true",
        headers=TOKEN_HEADERS,
        json={
            "post_type": "message",
            "message_type": "group",
            "group_id": 987654,
            "group_name": "24级计科通知群",
            "message_id": 101,
            "sender": {"card": "路人甲"},
            "message": [{"type": "text", "data": {"text": "收到"}}],
        },
    )
    assert chatter.status_code == 200
    assert chatter.json()["accepted"] is False

    # 2. Multi-part teacher notice with file metadata placeholder (no file content parsing)
    msg1 = client.post(
        "/api/ingest/onebot",
        headers=TOKEN_HEADERS,
        json={
            "post_type": "message",
            "message_type": "group",
            "group_id": 987654,
            "group_name": "24级计科通知群",
            "message_id": 102,
            "sender": {"card": "辅导员王老师"},
            "message": [
                {"type": "at", "data": {"qq": "all"}},
                {"type": "text", "data": {"text": "各位同学请查收国家助学金申请表，于2026年11月24日17:00前交至学工办。"}},
                {"type": "file", "data": {"file": "附件1_助学金申请表.docx"}},
            ],
        },
    )
    assert msg1.json()["accepted"] is True
    flushed = client.post("/api/ingest/flush-buffers").json()
    assert len(flushed["created_card_ids"]) == 1

    # 3. WeFlow Official Account XML push
    wf = client.post(
        "/api/ingest/weflow",
        headers=TOKEN_HEADERS,
        json={
            "messages": [
                {
                    "id": "wf_mp_001",
                    "talker": "gh_hdu_jwc",
                    "talkerName": "杭电教务",
                    "content": "<msg><appmsg><type>5</type><title>2026-2027学年第一学期期末考试安排公布</title><des>请全体本科生于2026年12月1日10:00起登录教务系统确认考试时间地点。</des><url></url></appmsg></msg>",
                }
            ]
        },
    )
    assert wf.status_code == 200
    assert wf.json()["mp_created"] == 1


def test_web_scraper_html_parsers():
    list_html = """
    <html><body>
      <div class="news_list">
        <ul>
          <li><a href="/2026/1118/c102a99881/page.htm">关于举办2026年大学生数学建模竞赛校内选拔赛的通知</a><span>2026-11-18</span></li>
          <li><a href="javascript:void(0)">更多</a></li>
        </ul>
      </div>
    </body></html>
    """
    links = extract_list_links(list_html, "https://jwc.hdu.edu.cn/tzgg/list.htm")
    assert len(links) == 1
    assert links[0]["url"] == "https://jwc.hdu.edu.cn/2026/1118/c102a99881/page.htm"

    detail_html = """
    <html><body>
      <h1 class="arti_title">关于举办2026年大学生数学建模竞赛校内选拔赛的通知</h1>
      <div class="wp_articlecontent">
        <p>请参赛同学于2026年11月30日18:00前完成报名表提交。</p>
        <a href="/_upload/article/files/baoming.xlsx">竞赛报名汇总表.xlsx</a>
      </div>
    </body></html>
    """
    detail = extract_article_detail(detail_html, links[0]["url"])
    assert "数学建模" in detail["title"]
    assert len(detail["attachments"]) == 1
    assert detail["attachments"][0]["name"] == "竞赛报名汇总表.xlsx"

    # Generic site banner <h1>研究生招生网</h1> must NOT clobber real notice link title
    szu_html = "<html><body><h1>研究生招生网</h1><div class='v_news_content'>深圳大学4427报考点温馨提示内容</div></body></html>"
    szu_detail = extract_article_detail(
        szu_html,
        "https://yz.szu.edu.cn/info/1041/15446.htm",
        fallback_title="深圳大学报考点（4427）2027年研考报名及材料审核温馨提示",
    )
    assert szu_detail["title"] == "深圳大学报考点（4427）2027年研考报名及材料审核温馨提示"


def test_spa_static_serving(client: TestClient):
    resp = client.get("/")
    assert resp.status_code == 200
    assert "校园信息聚合与 DDL 助手" in resp.text


def test_clean_inline_html_reader_and_retention_cleanup(client: TestClient):
    # 1. Inline spans and tables must NOT fracture sentences onto separate lines
    messy_html = """
    <html><body><div class="v_news_content">
      <p><span>截至目前，我校拟录取推免生</span><span style="color:red">2276</span><span>名。</span></p>
      <table><tr><th>学院</th><th>人数</th></tr><tr><td>计算机学院</td><td>120</td></tr></table>
    </div></body></html>
    """
    parsed = extract_article_detail(messy_html, "https://yz.szu.edu.cn/info/1.htm", "推免情况")
    assert "截至目前，我校拟录取推免生2276名。" in parsed["content"]
    assert "<table>" in parsed["html"]
    assert "style=" not in parsed["html"]

    # 2. Verify 4 statuses (unread -> read -> saved) and auto-purge of expired unsaved items
    from datetime import timedelta
    from sqlmodel import Session
    from app.database import engine
    from app.models import NoticeCard, RawMessage, now_local
    from app.pipeline.retention import purge_expired_unsaved_notices

    r_unsaved = client.post(
        "/api/ingest/manual",
        json={"title": "旧未保存通知", "content": "这是一条半年前采集的普通通知", "school_tag": "杭电"},
    ).json()
    r_saved = client.post(
        "/api/ingest/manual",
        json={"title": "旧已保存重要通知", "content": "这是一条半年前采集但用户保存了的通知", "school_tag": "杭电"},
    ).json()

    # Mark second one as 'saved'
    client.patch(f"/api/cards/{r_saved['card_id']}", json={"status": "saved"})

    # Backdate both items' collected_at / created_at by 185 days (> default 180 days)
    old_dt = now_local() - timedelta(days=185)
    with Session(engine) as session:
        for cid in (r_unsaved["card_id"], r_saved["card_id"]):
            c = session.get(NoticeCard, cid)
            assert c is not None
            c.created_at = old_dt
            rm = session.get(RawMessage, c.raw_message_id)
            if rm:
                rm.collected_at = old_dt
                session.add(rm)
            session.add(c)
        session.commit()

        purged_n = purge_expired_unsaved_notices(session)
        assert purged_n >= 1

    # Unsaved expired notice is gone; Saved notice remains intact!
    assert client.get(f"/api/cards/{r_unsaved['card_id']}").status_code == 404
    kept = client.get(f"/api/cards/{r_saved['card_id']}")
    assert kept.status_code == 200
    assert kept.json()["status"] == "saved"


def test_source_categories_crud_and_cascade(client: TestClient):
    # Create category
    cat_resp = client.post("/api/sources/categories", json={"name": "学科竞赛专网"})
    assert cat_resp.status_code == 200
    cat_id = cat_resp.json()["id"]

    # Create source under new category
    src_resp = client.post(
        "/api/sources",
        json={
            "source_type": "web",
            "name": "全国大学生数学建模网",
            "school_tag": "学科竞赛专网",
            "enabled": False,
            "config": {"url": "https://www.mcm.edu.cn/"},
        },
    )
    assert src_resp.status_code == 200
    src_id = src_resp.json()["id"]

    # Rename category -> cascades to channel
    ren_resp = client.patch(f"/api/sources/categories/{cat_id}", json={"name": "国家级竞赛"})
    assert ren_resp.status_code == 200
    all_sources = client.get("/api/sources").json()["items"]
    matched = next(s for s in all_sources if s["id"] == src_id)
    assert matched["school_tag"] == "国家级竞赛"

    # Delete category with delete_sources=True
    del_resp = client.delete(f"/api/sources/categories/{cat_id}?delete_sources=true")
    assert del_resp.status_code == 200
    remaining_ids = [s["id"] for s in client.get("/api/sources").json()["items"]]
    assert src_id not in remaining_ids


def test_dingtalk_ocr_parsing_and_ingest(client: TestClient):
    from app.collectors.dingtalk_adapter import parse_dingtalk_pane_lines

    sample_ocr_lines = [
        (127, 25, "瞍索或提问(CtrI+Shift+F)"),
        (126, 97, "工作涌知：杭州电了科技人学"),
        (159, 213, '记录异常，请以"上课啦"中该课程的考勤记录为准，'),
        (159, 258, "如果仍存在异议请及时向老师反馈！"),
        (158, 318, "上泮啦11月18囗19：09"),
        (446, 397, "0看详情"),
        (561, 518, "11月20日11："),
        (144, 589, "消息中心"),
        (223, 657, "11月23日（周一）18：30，高雅艺术进校园之浙江交响乐团专场演出将在下"),
        (163, 701, "沙校区学生活动中心剧院上演·欢迎各位同学前往观赏，登入青春杭电第二课堂"),
        (163, 747, "报名参加可获03分美育积分。"),
        (181, 795, "（团委）"),
        (561, 895, "11月21日13：54"),
        (193, 969, "中心11月21日13:54"),
        (215, 1035, '11月25日（周三）13：30·15：30，“芯承校韵，智启新声"第六届大演说家演'),
        (163, 1079, "讲比赛央赛将在下氵少校区第四教岍楼127举行。欢迎各位同学前往观赛，登入青"),
        (164, 1125, "春杭电第二课堂报名参加。"),
        (181, 1172, "（团委）"),
    ]

    parsed = parse_dingtalk_pane_lines(sample_ocr_lines)
    assert len(parsed) == 3
    assert parsed[0]["session_name"] == "工作通知：杭州电子科技大学"
    assert parsed[0]["sender_name"] == "上课啦"
    assert parsed[0]["published_at"] and parsed[0]["published_at"].endswith("-11-18T19:09:00")
    assert "上课啦" in parsed[0]["content"]
    assert "高雅艺术进校园之浙江交响乐团专场演出" in parsed[1]["content"]
    assert "0.3分美育积分" in parsed[1]["content"]
    assert "第六届大演说家演讲比赛总决赛" in parsed[2]["content"]
    assert "下沙校区第四教研楼127" in parsed[2]["content"]

    # Auth required for /api/ingest/dingtalk
    unauth = client.post("/api/ingest/dingtalk", json={"items": parsed})
    assert unauth.status_code == 401

    resp = client.post("/api/ingest/dingtalk", headers=TOKEN_HEADERS, json={"items": parsed})
    assert resp.status_code == 200
    body = resp.json()
    assert body["created"] == 3
    assert len(body["created_card_ids"]) == 3

    # Verify extracted activity timestamps on created cards
    created_cards = [client.get(f"/api/cards/{cid}").json() for cid in body["created_card_ids"]]
    deadlines = {c["primary_deadline"] for c in created_cards}
    assert any(dl and dl.endswith("-11-23T18:30:00") for dl in deadlines)
    assert any(dl and dl.endswith("-11-25T13:30:00") for dl in deadlines)

    # Re-posting same items should deduplicate cleanly
    dup_resp = client.post("/api/ingest/dingtalk", headers=TOKEN_HEADERS, json={"items": parsed})
    assert dup_resp.status_code == 200
    assert dup_resp.json()["created"] == 0
    assert dup_resp.json()["duplicates"] == 3
