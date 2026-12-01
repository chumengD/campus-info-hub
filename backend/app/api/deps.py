from typing import Optional
from fastapi import Depends, Header, HTTPException, Query
from sqlmodel import Session
from app.database import get_session
from app.settings_store import get_setting


def verify_ingest_token(
    session: Session = Depends(get_session),
    x_api_token: Optional[str] = Header(default=None),
    authorization: Optional[str] = Header(default=None),
    access_token: Optional[str] = Query(default=None),
) -> None:
    expected = get_setting(session, "api_token", "").strip()
    if not expected:
        return

    provided = ""
    if x_api_token:
        provided = x_api_token.strip()
    elif authorization and authorization.lower().startswith("bearer "):
        provided = authorization[7:].strip()
    elif access_token:
        provided = access_token.strip()

    if provided != expected:
        raise HTTPException(status_code=401, detail="Invalid or missing API Token")
