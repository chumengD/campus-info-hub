import os
from pathlib import Path
from sqlmodel import Session, SQLModel, create_engine
from sqlalchemy import event, text

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = BASE_DIR / "data" / "campus_hub.db"


def get_db_path() -> Path:
    env_path = os.environ.get("CAMPUS_HUB_DB_PATH")
    path = Path(env_path) if env_path else DEFAULT_DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def build_engine(db_path: Path | None = None):
    target = db_path or get_db_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(
        f"sqlite:///{target.as_posix()}",
        connect_args={"check_same_thread": False, "timeout": 30},
    )

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL;")
        cursor.execute("PRAGMA foreign_keys=ON;")
        cursor.close()

    return engine


engine = build_engine()


def migrate_message_channel_categories(conn) -> None:
    if conn.exec_driver_sql("PRAGMA user_version").scalar_one() >= 1:
        return

    # Only move the two built-in channels that carried the old default.
    for source_type, name in (("chaoxing", "学习通收件箱"), ("qq_group", "QQ群通知 (NapCat)")):
        params = {"source_type": source_type, "name": name}
        conn.execute(text("""
            UPDATE notice_cards SET school_tag = '通用'
            WHERE source_type = :source_type AND school_tag = '杭电'
              AND (channel_id IS NULL OR channel_id IN (
                SELECT id FROM source_channels WHERE source_type = :source_type
                  AND name = :name AND school_tag IN ('杭电', '通用')
              ))
        """), params)
        conn.execute(text("""
            UPDATE source_channels SET school_tag = '通用'
            WHERE source_type = :source_type AND name = :name AND school_tag = '杭电'
        """), params)
    conn.exec_driver_sql("PRAGMA user_version = 1")


def init_db(target_engine=None) -> None:
    from app import models  # noqa: F401

    eng = target_engine or engine
    SQLModel.metadata.create_all(eng)

    with eng.begin() as conn:
        card_cols = [row[1] for row in conn.execute(text("PRAGMA table_info(notice_cards)")).fetchall()]
        if "notice_type" not in card_cols:
            conn.execute(
                text("ALTER TABLE notice_cards ADD COLUMN notice_type TEXT DEFAULT 'actionable'")
            )
        # Migrate legacy 'todo' status to 'read' (since statuses are now unread | read | done | saved)
        conn.execute(text("UPDATE notice_cards SET status = 'read' WHERE status = 'todo'"))
        conn.execute(text("UPDATE notice_cards SET status = 'saved' WHERE is_starred = 1 AND status IN ('unread', 'read')"))

        raw_cols = [row[1] for row in conn.execute(text("PRAGMA table_info(raw_messages)")).fetchall()]
        if "raw_html" not in raw_cols:
            conn.execute(text("ALTER TABLE raw_messages ADD COLUMN raw_html TEXT DEFAULT ''"))
        if "is_purged" not in raw_cols:
            conn.execute(text("ALTER TABLE raw_messages ADD COLUMN is_purged INTEGER DEFAULT 0"))
        migrate_message_channel_categories(conn)


def get_session():
    with Session(engine) as session:
        yield session
