import copy
import json
import re
from datetime import datetime
from typing import Any, Optional
from urllib.parse import urljoin, urlparse
import httpx
from bs4 import BeautifulSoup, NavigableString, Tag
from sqlmodel import Session, select
from app.models import RawMessage, SourceChannel, now_local
from app.pipeline.ingestor import ingest_item

BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}

ATTACHMENT_EXTS = (".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".zip", ".rar", ".7z", ".csv")
CONTENT_SELECTORS = [
    "#js_content",
    ".wp_articlecontent",
    ".v_news_content",
    "#vsb_content",
    "#vsb_content_2",
    "#vsb_content_4",
    ".arti_content",
    ".article-content",
    ".news-content",
    ".content-body",
    "article",
]

GENERIC_SITE_TITLES = {
    "研究生招生网", "本科生招生网", "教务处", "教务部", "学生处", "通知公告",
    "公告", "工作动态", "学院新闻", "首页", "杭州电子科技大学", "深圳大学",
    "就业创业指导网", "图书馆",
}

BLOCK_TAGS = {
    "p", "div", "section", "article", "header", "footer", "aside",
    "h1", "h2", "h3", "h4", "h5", "h6",
    "ul", "ol", "li", "dl", "dt", "dd",
    "table", "thead", "tbody", "tfoot", "tr", "blockquote", "pre", "hr",
}

ALLOWED_READER_TAGS = {
    "p", "h1", "h2", "h3", "h4", "ul", "ol", "li",
    "table", "thead", "tbody", "tr", "th", "td",
    "strong", "b", "a", "br", "blockquote", "img",
}


def decode_html_bytes(raw_bytes: bytes, content_type: str = "") -> str:
    ct_match = re.search(r"charset=([\w\-]+)", content_type, re.I)
    candidates = []
    if ct_match:
        candidates.append(ct_match.group(1))
    head_ascii = raw_bytes[:2048].decode("ascii", errors="ignore")
    meta_match = re.search(r"charset=[\"']?([\w\-]+)", head_ascii, re.I)
    if meta_match:
        candidates.append(meta_match.group(1))
    candidates.extend(["utf-8", "gb18030", "gbk"])

    for enc in candidates:
        try:
            return raw_bytes.decode(enc)
        except (LookupError, UnicodeDecodeError):
            continue
    return raw_bytes.decode("utf-8", errors="replace")


def _parse_date_str(text: str, ref_year: int) -> Optional[datetime]:
    m_dt = re.search(
        r"(20\d{2})[-/.年](\d{1,2})[-/.月](\d{1,2})日?\s+(\d{1,2}):(\d{2})",
        text,
    )
    if m_dt:
        try:
            return datetime(
                int(m_dt.group(1)),
                int(m_dt.group(2)),
                int(m_dt.group(3)),
                int(m_dt.group(4)),
                int(m_dt.group(5)),
            )
        except ValueError:
            pass

    m = re.search(r"(20\d{2})[-/.年](\d{1,2})[-/.月](\d{1,2})", text)
    if m:
        try:
            return datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)), 0, 0)
        except ValueError:
            return None
    m2 = re.search(r"(?<!\d)(\d{1,2})[-/.](\d{1,2})(?!\d)", text)
    if m2:
        try:
            return datetime(ref_year, int(m2.group(1)), int(m2.group(2)), 0, 0)
        except ValueError:
            return None
    return None


def extract_clean_paragraphs_and_html(content_node: Tag, page_url: str) -> tuple[str, str]:
    """
    Convert messy CMS HTML into:
    1) Natural paragraph text WITHOUT breaking lines inside inline <span>/<a>/<strong> tags!
    2) Clean, sanitized reader HTML preserving paragraphs, tables, lists, links, and images.
    """
    work_root = copy.copy(content_node)

    for bad in work_root(["script", "style", "noscript", "iframe", "svg", "form", "button", "input"]):
        bad.decompose()

    # 1. Extract natural block-aware plain text (inline tags merge smoothly without mid-sentence \n!)
    chunks: list[str] = []

    def _walk_text(node: Any) -> None:
        if isinstance(node, NavigableString):
            s = re.sub(r"[\r\n\t]+", " ", str(node))
            chunks.append(s)
            return
        if not isinstance(node, Tag):
            return
        name = node.name.lower()
        if name == "br":
            chunks.append("\n")
            return
        is_block = name in BLOCK_TAGS
        if is_block:
            chunks.append("\n")
        if name in ("td", "th"):
            for child in node.children:
                _walk_text(child)
            chunks.append("  |  ")
            return
        for child in node.children:
            _walk_text(child)
        if is_block:
            chunks.append("\n")

    _walk_text(work_root)
    raw_joined = "".join(chunks)
    clean_lines: list[str] = []
    for ln in raw_joined.splitlines():
        normalized = re.sub(r"[ \t\u3000\xa0]+", " ", ln).strip()
        normalized = re.sub(r"\s*\|\s*$", "", normalized).strip()
        if normalized:
            clean_lines.append(normalized)
    clean_text = "\n\n".join(clean_lines)

    # 2. Sanitize DOM into clean Reader HTML
    for tag in list(work_root.find_all(True)):
        tname = tag.name.lower()
        if tname == "div":
            # Convert leaf text divs to <p>, unwrap pure layout container divs
            if tag.find(BLOCK_TAGS):
                tag.unwrap()
                continue
            tag.name = "p"
            tname = "p"

        if tname not in ALLOWED_READER_TAGS:
            tag.unwrap()
            continue

        # Keep only safe semantic attributes
        new_attrs: dict[str, str] = {}
        if tname == "a":
            href = (tag.get("href") or "").strip()
            if href and not href.startswith(("javascript:", "#")):
                new_attrs["href"] = urljoin(page_url, href)
                new_attrs["target"] = "_blank"
                new_attrs["rel"] = "noopener noreferrer"
            else:
                tag.unwrap()
                continue
        elif tname == "img":
            src = (tag.get("src") or tag.get("data-src") or "").strip()
            if src and not src.startswith("data:image/gif"):
                new_attrs["src"] = urljoin(page_url, src)
                if tag.get("alt"):
                    new_attrs["alt"] = str(tag.get("alt"))[:80]
            else:
                tag.decompose()
                continue
        elif tname in ("td", "th"):
            for span_attr in ("colspan", "rowspan"):
                if tag.get(span_attr):
                    new_attrs[span_attr] = str(tag.get(span_attr))

        tag.attrs = new_attrs

    # Remove empty paragraphs
    for p in list(work_root.find_all(["p", "h1", "h2", "h3", "h4", "li"])):
        if not p.get_text(strip=True) and not p.find("img"):
            p.decompose()

    clean_html = "".join(str(c) for c in work_root.children).strip()
    # If content has no block wrappers at all, wrap paragraphs cleanly
    if clean_html and not re.search(r"<(p|table|ul|ol|h[1-4])\b", clean_html, re.I):
        clean_html = "".join(f"<p>{ln}</p>" for ln in clean_lines)

    return clean_text[:15000], clean_html[:45000]


def extract_list_links(
    html: str,
    base_url: str,
    list_selector: str = "",
    max_items: int = 10,
) -> list[dict[str, Any]]:
    soup = BeautifulSoup(html, "lxml")
    base_host = urlparse(base_url).netloc
    ref_year = now_local().year

    if list_selector and list_selector.strip():
        anchors = soup.select(list_selector.strip())
    else:
        anchors = soup.find_all("a", href=True)

    items: list[dict[str, Any]] = []
    seen_urls: set[str] = set()

    for a in anchors:
        href = (a.get("href") or "").strip()
        if not href or href.startswith(("javascript:", "mailto:", "#")):
            continue
        full_url = urljoin(base_url, href)
        parsed = urlparse(full_url)
        if parsed.scheme not in ("http", "https"):
            continue
        if re.search(r"(list\d*\.htm|index\d*\.htm|/page/\d+|login|sso\.hdu)", full_url, re.I):
            if full_url.rstrip("/") == base_url.rstrip("/") or not list_selector:
                continue
        if any(parsed.path.lower().endswith(ext) for ext in (".jpg", ".png", ".gif", ".css", ".js")):
            continue
        if full_url in seen_urls:
            continue

        title = str(a.get("title") or "").strip()
        if not title:
            title = re.sub(r"\s+", " ", a.get_text(" ", strip=True)).strip()
        title = re.sub(r"\s*20\d{2}[-/.]\d{1,2}[-/.]\d{1,2}\s*$", "", title).strip()
        if len(title) > 90:
            title = title[:88] + "…"
        if len(title) < 6 or title in ("更多", "查看更多", "下一页", "上一页", "首页", "尾页", "详情"):
            continue

        parent_text = ""
        if a.parent:
            parent_text = a.parent.get_text(" ", strip=True)
            if a.parent.name not in ("li", "tr") and a.parent.parent and len(parent_text) < 60:
                parent_text = a.parent.parent.get_text(" ", strip=True)

        pub_dt = _parse_date_str(parent_text, ref_year)

        score = 0
        if parsed.netloc == base_host or parsed.netloc.endswith("." + base_host.split(".", 1)[-1]):
            score += 2
        if pub_dt is not None:
            score += 4
        if re.search(r"(/\d{4}/|\d{4,}\.htm|content|info/|article|notice|tzgg|detail)", full_url, re.I):
            score += 3
        if len(title) >= 10:
            score += 2

        if not list_selector and score < 4:
            continue

        seen_urls.add(full_url)
        items.append(
            {
                "url": full_url,
                "title": title,
                "published_at": pub_dt,
                "score": score,
            }
        )

    if not list_selector:
        items.sort(key=lambda x: (x["published_at"] is not None, x["score"]), reverse=True)

    return items[:max_items]


def extract_article_detail(html: str, page_url: str, fallback_title: str = "") -> dict[str, Any]:
    soup = BeautifulSoup(html, "lxml")
    for tag in soup(["script", "style", "noscript", "iframe", "svg"]):
        tag.decompose()

    title = ""
    for sel in (
        "#activity-name",
        ".arti_title",
        ".article-title",
        ".content-title",
        ".news-title",
        "form[name*='_newscontent_fromname'] h1",
        "form[name*='_newscontent_fromname'] h2",
        "h1",
        "h2",
        "title",
    ):
        node = soup.select_one(sel)
        if not node:
            continue
        cand = re.sub(r"\s+", " ", node.get_text(" ", strip=True)).strip()
        if sel == "title" and ("-" in cand or "_" in cand):
            cand = re.split(r"[-_|]", cand)[0].strip()
        if cand in GENERIC_SITE_TITLES or cand.endswith(("招生网", "教务处", "办公网", "学院")):
            continue
        if len(cand) >= 5:
            title = cand
            break

    if fallback_title and (not title or (len(title) <= 8 and len(fallback_title) >= 10)):
        title = fallback_title
    if not title:
        title = fallback_title or page_url

    content_node = None
    for sel in CONTENT_SELECTORS:
        node = soup.select_one(sel)
        if node and len(node.get_text(strip=True)) >= 10:
            content_node = node
            break

    if content_node is None:
        best_node = None
        best_len = 0
        for cand in soup.find_all(["main", "section", "div"]):
            txt = cand.get_text(" ", strip=True)
            if 20 <= len(txt) <= 25000 and len(txt) > best_len:
                if len(cand.find_all("div")) > 25:
                    continue
                best_len = len(txt)
                best_node = cand
        content_node = best_node or soup.body or soup

    attachments: list[dict[str, str]] = []
    seen_att: set[str] = set()
    search_scope = content_node if content_node else soup
    for a in search_scope.find_all("a", href=True):
        href = (a.get("href") or "").strip()
        if not href or href.startswith(("javascript:", "#")):
            continue
        att_url = urljoin(page_url, href)
        lower_href = att_url.lower()
        att_name = re.sub(r"\s+", " ", a.get_text(" ", strip=True)).strip()
        is_att = (
            any(lower_href.endswith(ext) or f"{ext}?" in lower_href for ext in ATTACHMENT_EXTS)
            or any(kw in lower_href for kw in ("download.jsp", "_upload/article/files", "attach", "downloadfile"))
            or any(att_name.lower().endswith(ext) for ext in ATTACHMENT_EXTS)
        )
        if is_att and att_url not in seen_att:
            seen_att.add(att_url)
            attachments.append(
                {
                    "name": att_name or urlparse(att_url).path.split("/")[-1] or "通知附件",
                    "url": att_url,
                    "kind": "file",
                }
            )

    clean_text, clean_html = extract_clean_paragraphs_and_html(content_node, page_url)

    pub_dt: Optional[datetime] = None
    for meta_sel in (".arti_metas", ".arti_update", ".article-meta", ".info", "#publish_time"):
        mnode = soup.select_one(meta_sel)
        if mnode:
            pub_dt = _parse_date_str(mnode.get_text(" ", strip=True), now_local().year)
            if pub_dt:
                break
    if pub_dt is None:
        full_page_txt = soup.get_text(" ", strip=True)
        pub_label = re.search(
            r"(?:发布时间|发布日期|发表时间|日期)[：:\s]*(20\d{2}[-/.年]\d{1,2}[-/.月]\d{1,2}日?(?:\s+\d{1,2}:\d{2})?)",
            full_page_txt,
        )
        if pub_label:
            pub_dt = _parse_date_str(pub_label.group(1), now_local().year)

    return {
        "title": title,
        "content": clean_text,
        "html": clean_html,
        "attachments": attachments,
        "published_at": pub_dt,
    }


async def fetch_single_article(url: str) -> dict[str, Any]:
    async with httpx.AsyncClient(
        headers=BROWSER_HEADERS,
        follow_redirects=True,
        timeout=20.0,
        verify=False,
    ) as client:
        resp = await client.get(url)
        resp.raise_for_status()
        html = decode_html_bytes(resp.content, resp.headers.get("content-type", ""))
        return extract_article_detail(html, str(resp.url))


async def sync_web_channel(session: Session, channel: SourceChannel) -> dict[str, Any]:
    now = now_local()
    channel.last_check_at = now
    try:
        cfg = json.loads(channel.config_json or "{}")
    except Exception:
        cfg = {}

    list_url = (cfg.get("url") or "").strip()
    list_selector = (cfg.get("list_selector") or "").strip()
    if not list_url:
        channel.status = "error"
        channel.last_error = "栏目 URL 为空"
        session.add(channel)
        session.commit()
        return {"ok": False, "error": channel.last_error, "created": 0}

    try:
        async with httpx.AsyncClient(
            headers=BROWSER_HEADERS,
            follow_redirects=True,
            timeout=20.0,
            verify=False,
        ) as client:
            resp = await client.get(list_url)
            resp.raise_for_status()
            list_html = decode_html_bytes(resp.content, resp.headers.get("content-type", ""))
            links = extract_list_links(list_html, str(resp.url), list_selector=list_selector, max_items=10)

            created_count = 0
            checked_count = len(links)
            for item in links:
                art_url = item["url"]
                already = session.exec(
                    select(RawMessage)
                    .where(RawMessage.source_type == "web")
                    .where(RawMessage.external_id == art_url)
                ).first()
                if already:
                    continue

                try:
                    d_resp = await client.get(art_url)
                    d_resp.raise_for_status()
                    d_html = decode_html_bytes(d_resp.content, d_resp.headers.get("content-type", ""))
                    detail = extract_article_detail(d_html, str(d_resp.url), fallback_title=item["title"])
                except Exception:
                    detail = {
                        "title": item["title"],
                        "content": f"{item['title']}\n\n原文链接：{art_url}",
                        "html": "",
                        "attachments": [],
                        "published_at": item["published_at"],
                    }

                if not detail["content"].strip():
                    continue

                outcome = await ingest_item(
                    session,
                    source_type="web",
                    external_id=art_url,
                    title=detail["title"] or item["title"],
                    raw_content=detail["content"],
                    raw_html=detail.get("html", ""),
                    channel_id=channel.id,
                    channel_name=channel.name,
                    school_tag=channel.school_tag,
                    source_url=art_url,
                    attachments=detail["attachments"],
                    published_at=item["published_at"] or detail["published_at"],
                )
                if outcome.status == "created":
                    created_count += 1

        channel.status = "ok"
        channel.last_success_at = now_local()
        channel.last_error = None
        session.add(channel)
        session.commit()
        return {"ok": True, "checked": checked_count, "created": created_count}
    except Exception as exc:
        channel.status = "error"
        channel.last_error = (str(exc) or type(exc).__name__)[:300]
        session.add(channel)
        session.commit()
        return {"ok": False, "error": channel.last_error, "created": 0}
