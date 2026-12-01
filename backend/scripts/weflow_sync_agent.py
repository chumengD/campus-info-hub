"""
上云模式专用：本机 WeFlow 轻量同步脚本 (weflow_sync_agent.py)

当后端部署在远程云服务器（Docker）时，由于 PC 微信与 WeFlow 仍运行在个人电脑本地 (127.0.0.1:5031)，
可在本地电脑运行本脚本，定时从本地 WeFlow 读取增量群消息与已关注公众号新推文，并安全推送至云端后端。

用法：
  uv run python scripts/weflow_sync_agent.py --hub-url https://your-server.example.com --token campus-hub-local-token
"""

import argparse
import time
import httpx


def run_sync_loop(hub_url: str, api_token: str, weflow_url: str, interval: int) -> None:
    hub_base = hub_url.rstrip("/")
    wf_base = weflow_url.rstrip("/")
    seen_ids: set[str] = set()
    print(f"[WeFlow Sync Agent] 已启动：本地 WeFlow({wf_base}) -> 聚合后端({hub_base})")

    with httpx.Client(timeout=15.0) as client:
        while True:
            try:
                resp = client.get(f"{wf_base}/api/v1/sessions", params={"limit": 30})
                resp.raise_for_status()
                payload = resp.json()
                sessions = payload.get("data", []) if isinstance(payload, dict) else payload

                batch = []
                for sess in sessions or []:
                    if not isinstance(sess, dict):
                        continue
                    talker = str(sess.get("username") or sess.get("talker") or "")
                    t_name = str(sess.get("displayName") or sess.get("nickname") or talker)
                    if not (talker.endswith("@chatroom") or talker.startswith("gh_")):
                        continue

                    m_resp = client.get(f"{wf_base}/api/v1/messages", params={"talker": talker, "limit": 10})
                    if m_resp.status_code != 200:
                        continue
                    m_json = m_resp.json()
                    msgs = (
                        m_json.get("data")
                        if isinstance(m_json, dict) and isinstance(m_json.get("data"), list)
                        else m_json
                        if isinstance(m_json, list)
                        else []
                    )
                    for m in msgs:
                        if not isinstance(m, dict):
                            continue
                        mid = f"{talker}:{m.get('id') or m.get('msgSvrId') or m.get('localId')}"
                        if mid in seen_ids:
                            continue
                        seen_ids.add(mid)
                        m.setdefault("talker", talker)
                        m.setdefault("talkerName", t_name)
                        batch.append(m)

                if batch:
                    push_resp = client.post(
                        f"{hub_base}/api/ingest/weflow",
                        headers={"X-API-Token": api_token},
                        json={"messages": batch},
                    )
                    push_resp.raise_for_status()
                    print(f"[WeFlow Sync Agent] 已推送 {len(batch)} 条新会话消息: {push_resp.json()}")
            except Exception as exc:
                print(f"[WeFlow Sync Agent] 轮询异常: {exc}")

            if len(seen_ids) > 5000:
                seen_ids.clear()
            time.sleep(interval)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="WeFlow -> Campus Info Hub 增量同步代理")
    parser.add_argument("--hub-url", default="http://127.0.0.1:8000", help="聚合后端服务地址")
    parser.add_argument("--token", default="campus-hub-local-token", help="后端 X-API-Token")
    parser.add_argument("--weflow-url", default="http://127.0.0.1:5031", help="本机 WeFlow HTTP API 地址")
    parser.add_argument("--interval", type=int, default=60, help="轮询间隔秒数")
    args = parser.parse_args()
    run_sync_loop(args.hub_url, args.token, args.weflow_url, args.interval)
