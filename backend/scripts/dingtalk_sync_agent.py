"""
本机钉钉窗口与截图同步代理 (dingtalk_sync_agent.py)

用于在 Windows 桌面会话中读取已打开的钉钉窗口（工作通知 / 群公告）或指定钉钉截图，
通过 Windows 原生 OCR 拆分提取通知条目后增量推送至 Campus Info Hub 后端 (/api/ingest/dingtalk)。

用法：
  uv run python scripts/dingtalk_sync_agent.py --once
  uv run python scripts/dingtalk_sync_agent.py --image C:\\path\\to\\dingtalk.png
  uv run python scripts/dingtalk_sync_agent.py --interval 60 --hub-url http://127.0.0.1:8000
"""

import argparse
import sys
import time
from pathlib import Path
from typing import Any
import httpx

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.collectors.dingtalk_adapter import (  # noqa: E402
    capture_live_dingtalk_window_image,
    parse_dingtalk_pane_lines,
    run_windows_ocr_on_image,
)


def push_items(
    client: httpx.Client,
    hub_base: str,
    api_token: str,
    items: list[dict[str, Any]],
    school_tag: str = "",
    source_name: str = "",
) -> dict[str, Any]:
    if not items:
        return {"ok": True, "created": 0, "duplicates": 0, "total": 0}
    resp = client.post(
        f"{hub_base}/api/ingest/dingtalk",
        headers={"X-API-Token": api_token},
        json={
            "items": items,
            "school_tag": school_tag,
            "source_name": source_name,
        },
    )
    resp.raise_for_status()
    return resp.json()


def sync_from_image(
    hub_url: str,
    api_token: str,
    image_path: str,
    crop_right_pane: bool = True,
    school_tag: str = "",
    source_name: str = "",
) -> dict[str, Any]:
    lines = run_windows_ocr_on_image(image_path, crop_right_pane=crop_right_pane)
    items = parse_dingtalk_pane_lines(lines)
    with httpx.Client(timeout=20.0) as client:
        res = push_items(
            client,
            hub_url.rstrip("/"),
            api_token,
            items,
            school_tag=school_tag,
            source_name=source_name,
        )
    print(f"[DingTalk Sync Agent] 图片识别完成：提取 {len(items)} 条 -> {res}")
    return res


def sync_once_live(
    client: httpx.Client,
    hub_base: str,
    api_token: str,
    seen_ids: set[str],
    school_tag: str = "",
    source_name: str = "",
) -> bool:
    cap = capture_live_dingtalk_window_image()
    if not cap.get("ok"):
        print(f"[DingTalk Sync Agent] 暂未采集到钉钉窗口: {cap.get('error')}")
        return False

    items = cap.get("items") or []
    fresh = [it for it in items if it.get("external_id") not in seen_ids]
    if not fresh:
        print(f"[DingTalk Sync Agent] 窗口内 {len(items)} 条通知均已同步，无新增")
        return True

    res = push_items(
        client,
        hub_base,
        api_token,
        fresh,
        school_tag=school_tag,
        source_name=source_name,
    )
    for it in fresh:
        if it.get("external_id"):
            seen_ids.add(str(it["external_id"]))
    print(f"[DingTalk Sync Agent] 窗口同步成功（新推送 {len(fresh)} 条）: {res}")
    return True


def run_sync_loop(
    hub_url: str,
    api_token: str,
    interval: int,
    once: bool = False,
    school_tag: str = "",
    source_name: str = "",
) -> None:
    hub_base = hub_url.rstrip("/")
    seen_ids: set[str] = set()
    print(f"[DingTalk Sync Agent] 已启动：本机钉钉窗口 -> 聚合后端 ({hub_base})")

    with httpx.Client(timeout=20.0) as client:
        while True:
            try:
                sync_once_live(
                    client,
                    hub_base,
                    api_token,
                    seen_ids,
                    school_tag=school_tag,
                    source_name=source_name,
                )
            except Exception as exc:
                print(f"[DingTalk Sync Agent] 同步异常: {exc}")

            if once:
                break
            if len(seen_ids) > 5000:
                seen_ids.clear()
            time.sleep(max(10, interval))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="本机钉钉窗口/截图 -> Campus Info Hub 同步代理")
    parser.add_argument("--hub-url", default="http://127.0.0.1:8000", help="聚合后端服务地址")
    parser.add_argument("--token", default="campus-hub-local-token", help="后端 X-API-Token")
    parser.add_argument("--interval", type=int, default=60, help="常驻轮询间隔秒数")
    parser.add_argument("--once", action="store_true", help="立即执行一次本机钉钉窗口抓取后退出")
    parser.add_argument("--image", default="", help="从指定钉钉截图路径识别并导入通知")
    parser.add_argument("--no-crop", action="store_true", help="处理 --image 时不自动裁剪右侧消息面板")
    parser.add_argument("--school-tag", default="", help="覆盖归属分类（如：杭电）")
    parser.add_argument("--source-name", default="", help="覆盖来源名称")
    args = parser.parse_args()

    if args.image:
        sync_from_image(
            args.hub_url,
            args.token,
            args.image,
            crop_right_pane=not args.no_crop,
            school_tag=args.school_tag,
            source_name=args.source_name,
        )
    else:
        run_sync_loop(
            args.hub_url,
            args.token,
            args.interval,
            once=args.once,
            school_tag=args.school_tag,
            source_name=args.source_name,
        )
