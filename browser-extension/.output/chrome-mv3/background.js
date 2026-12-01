// entrypoints/background.ts
var DEFAULT_CONFIG = {
  hubUrl: "http://127.0.0.1:8000",
  apiToken: "campus-hub-local-token",
  intervalMinutes: 20
};
var ALARM_NAME = "campus-hub-chaoxing-sync";
async function getConfig() {
  const stored = await chrome.storage.local.get(["extConfig"]);
  return { ...DEFAULT_CONFIG, ...stored.extConfig || {} };
}
async function saveSyncState(state) {
  await chrome.storage.local.set({ syncState: state });
}
function stripHtml(html) {
  return (html || "").replace(/<br\s*\/?>/gi, "\n").replace(/<\/p>/gi, "\n").replace(/<[^>]+>/g, " ").replace(/&nbsp;/gi, " ").replace(/&lt;/gi, "<").replace(/&gt;/gi, ">").replace(/&amp;/gi, "&").replace(/[ \t]+/g, " ").replace(/\n\s*\n/g, "\n").trim();
}
async function reportHeartbeat(cfg, status, error, checkedCount = 0) {
  const base = cfg.hubUrl.replace(/\/+$/, "");
  await fetch(`${base}/api/ingest/chaoxing/heartbeat`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-API-Token": cfg.apiToken
    },
    body: JSON.stringify({ status, error, checked_count: checkedCount })
  });
}
async function pushCandidateNotices(cfg, rawList) {
  const base = cfg.hubUrl.replace(/\/+$/, "");
  if (rawList.length === 0) {
    await reportHeartbeat(cfg, "ok", void 0, 0);
    return { created: 0, checked: 0 };
  }
  const checkResp = await fetch(`${base}/api/ingest/chaoxing/check-ids`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-API-Token": cfg.apiToken
    },
    body: JSON.stringify({ ids: rawList.map((n) => n.id) })
  });
  if (!checkResp.ok) {
    throw new Error(`\u540E\u7AEF\u9274\u6743\u6216\u8FDE\u63A5\u5931\u8D25 (HTTP ${checkResp.status})`);
  }
  const { missing_ids: missingIds = [] } = await checkResp.json();
  const missingSet = new Set(missingIds);
  if (missingSet.size === 0) {
    await reportHeartbeat(cfg, "ok", void 0, rawList.length);
    return { created: 0, checked: rawList.length };
  }
  const batchItems = [];
  for (const item of rawList) {
    if (!missingSet.has(item.id)) continue;
    let fullContent = item.content;
    if ((!fullContent || fullContent.length < 12 || fullContent.endsWith("...")) && item.uuid) {
      try {
        const detailBody = new URLSearchParams({
          id: item.id.replace(/^cx:/, ""),
          noticeId: item.uuid,
          uuid: item.uuid
        });
        const dResp = await fetch("https://notice.chaoxing.com/pc/notice/getNoticeDetail", {
          method: "POST",
          credentials: "include",
          headers: { "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8" },
          body: detailBody.toString()
        });
        if (dResp.ok) {
          const dText = await dResp.text();
          try {
            const dj = JSON.parse(dText);
            const detailObj = dj.notice || dj.data || dj;
            const extracted = stripHtml(
              detailObj.completeContent || detailObj.content || detailObj.noticeContent || ""
            );
            if (extracted.length > fullContent.length) {
              fullContent = extracted;
            }
          } catch {
            const stripped = stripHtml(dText);
            if (stripped.length > fullContent.length && stripped.length < 1e4) {
              fullContent = stripped;
            }
          }
        }
      } catch {
      }
    }
    batchItems.push({
      external_id: item.id,
      title: item.title || "\u5B66\u4E60\u901A\u901A\u77E5",
      content: fullContent || item.title,
      sender_name: item.sender || "\u5B66\u4E60\u901A\u77E5",
      source_url: "https://i.mooc.chaoxing.com/space/index",
      published_at: item.sendTime || null,
      attachments: item.attachments || []
    });
  }
  const pushResp = await fetch(`${base}/api/ingest/chaoxing/batch`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-API-Token": cfg.apiToken
    },
    body: JSON.stringify({ items: batchItems })
  });
  if (!pushResp.ok) {
    throw new Error(`\u63A8\u9001\u901A\u77E5\u6279\u6B21\u5931\u8D25 (HTTP ${pushResp.status})`);
  }
  const pushJson = await pushResp.json();
  return { created: pushJson.created || 0, checked: rawList.length };
}
async function runBackgroundChaoxingSync() {
  const cfg = await getConfig();
  const nowIso = (/* @__PURE__ */ new Date()).toISOString();
  try {
    const form = new URLSearchParams({
      type: "2",
      notice_type: "2",
      lastValue: "",
      folderUUID: "",
      kw: ""
    });
    const resp = await fetch("https://notice.chaoxing.com/pc/notice/getNoticeList", {
      method: "POST",
      credentials: "include",
      headers: {
        "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
        Accept: "application/json, text/plain, */*"
      },
      body: form.toString()
    });
    if (resp.url.includes("passport2.chaoxing.com") || resp.url.includes("/login") || resp.status === 401 || resp.status === 403) {
      chrome.action.setBadgeText({ text: "EXP" });
      chrome.action.setBadgeBackgroundColor({ color: "#d97706" });
      await reportHeartbeat(cfg, "auth_expired", "\u5B66\u4E60\u901A\u767B\u5F55\u6001\u5DF2\u5931\u6548\uFF0C\u8BF7\u5728\u6D4F\u89C8\u5668\u91CD\u65B0\u767B\u5F55\u5B66\u4E60\u901A");
      const st2 = {
        lastSyncAt: nowIso,
        lastStatus: "auth_expired",
        lastMessage: "\u5B66\u4E60\u901A Cookie \u5DF2\u8FC7\u671F\uFF0C\u8BF7\u6253\u5F00\u5B66\u4E60\u901A\u7F51\u9875\u91CD\u65B0\u767B\u5F55",
        lastCreatedCount: 0
      };
      await saveSyncState(st2);
      return st2;
    }
    const rawText = await resp.text();
    if (rawText.includes("passport2.chaoxing.com/login") || rawText.includes("\u7528\u6237\u767B\u5F55")) {
      chrome.action.setBadgeText({ text: "EXP" });
      chrome.action.setBadgeBackgroundColor({ color: "#d97706" });
      await reportHeartbeat(cfg, "auth_expired", "\u5B66\u4E60\u901A\u672A\u767B\u5F55\u6216\u4F1A\u8BDD\u5DF2\u8FC7\u671F");
      const st2 = {
        lastSyncAt: nowIso,
        lastStatus: "auth_expired",
        lastMessage: "\u5B66\u4E60\u901A\u672A\u767B\u5F55\uFF0C\u8BF7\u767B\u5F55 i.mooc.chaoxing.com",
        lastCreatedCount: 0
      };
      await saveSyncState(st2);
      return st2;
    }
    let rawNotices = [];
    try {
      const json = JSON.parse(rawText);
      if (json.status === false && String(json.msg || "").includes("\u767B\u5F55")) {
        throw new Error("AUTH_EXPIRED");
      }
      rawNotices = json.notices?.list || json.notices || json.noticeList || json.data?.list || json.list || [];
    } catch (e) {
      if (e?.message === "AUTH_EXPIRED") {
        chrome.action.setBadgeText({ text: "EXP" });
        chrome.action.setBadgeBackgroundColor({ color: "#d97706" });
        await reportHeartbeat(cfg, "auth_expired", "\u5B66\u4E60\u901A\u63A5\u53E3\u8FD4\u56DE\u672A\u767B\u5F55");
        const st2 = {
          lastSyncAt: nowIso,
          lastStatus: "auth_expired",
          lastMessage: "\u5B66\u4E60\u901A\u767B\u5F55\u5DF2\u8FC7\u671F\uFF0C\u8BF7\u91CD\u65B0\u767B\u5F55",
          lastCreatedCount: 0
        };
        await saveSyncState(st2);
        return st2;
      }
    }
    const normalized = (Array.isArray(rawNotices) ? rawNotices : []).slice(0, 25).map((n) => {
      const rawId = String(n.id || n.idNotice || n.uuid || n.iduuid || "");
      const uuid = String(n.uuid || n.iduuid || n.noticeId || "");
      const title = stripHtml(String(n.title || n.noticeTitle || "\u5B66\u4E60\u901A\u901A\u77E5"));
      const content = stripHtml(
        String(n.completeContent || n.content || n.summary || n.title || "")
      );
      const sender = String(n.createrName || n.sendName || n.senderName || "\u5B66\u4E60\u901A\u77E5");
      const sendTime = String(n.sendTime || n.createTime || "");
      const atts = [];
      if (Array.isArray(n.attachment)) {
        n.attachment.forEach((a) => {
          if (a?.name) {
            atts.push({ name: String(a.name), url: String(a.url || ""), kind: "file" });
          }
        });
      }
      return {
        id: `cx:${rawId || uuid || `${title}-${sendTime}`}`,
        uuid,
        title,
        content,
        sender,
        sendTime,
        attachments: atts
      };
    });
    const { created, checked } = await pushCandidateNotices(cfg, normalized);
    chrome.action.setBadgeText({ text: "" });
    const st = {
      lastSyncAt: nowIso,
      lastStatus: "ok",
      lastMessage: `\u540C\u6B65\u6210\u529F\uFF1A\u68C0\u67E5 ${checked} \u6761\uFF0C\u65B0\u589E\u5165\u5E93 ${created} \u6761`,
      lastCreatedCount: created
    };
    await saveSyncState(st);
    return st;
  } catch (err) {
    chrome.action.setBadgeText({ text: "ERR" });
    chrome.action.setBadgeBackgroundColor({ color: "#e11d48" });
    try {
      await reportHeartbeat(cfg, "error", err?.message || "\u6269\u5C55\u540C\u6B65\u5F02\u5E38");
    } catch {
    }
    const st = {
      lastSyncAt: nowIso,
      lastStatus: "error",
      lastMessage: `\u5F02\u5E38\uFF1A${err?.message || "\u8BF7\u786E\u8BA4\u672C\u5730\u540E\u7AEF 127.0.0.1:8000 \u5DF2\u542F\u52A8"}`,
      lastCreatedCount: 0
    };
    await saveSyncState(st);
    return st;
  }
}
async function scheduleAlarm() {
  const cfg = await getConfig();
  const period = Math.max(5, Number(cfg.intervalMinutes) || 20);
  await chrome.alarms.clear(ALARM_NAME);
  chrome.alarms.create(ALARM_NAME, { periodInMinutes: period });
}
function registerListeners() {
  chrome.runtime.onInstalled.addListener(() => {
    scheduleAlarm();
  });
  chrome.runtime.onStartup.addListener(() => {
    scheduleAlarm();
    runBackgroundChaoxingSync();
  });
  chrome.alarms.onAlarm.addListener((alarm) => {
    if (alarm.name === ALARM_NAME) {
      runBackgroundChaoxingSync();
    }
  });
  chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
    if (msg?.type === "SYNC_NOW") {
      runBackgroundChaoxingSync().then((st) => sendResponse(st));
      return true;
    }
    if (msg?.type === "CONFIG_UPDATED") {
      scheduleAlarm().then(() => runBackgroundChaoxingSync().then((st) => sendResponse(st)));
      return true;
    }
    if (msg?.type === "DOM_NOTICES_CAPTURED" && Array.isArray(msg.notices)) {
      getConfig().then((cfg) => pushCandidateNotices(cfg, msg.notices)).then(async ({ created, checked }) => {
        chrome.action.setBadgeText({ text: "" });
        const st = {
          lastSyncAt: (/* @__PURE__ */ new Date()).toISOString(),
          lastStatus: "ok",
          lastMessage: `\u9875\u9762\u8F85\u52A9\u91C7\u96C6\uFF1A\u68C0\u67E5 ${checked} \u6761\uFF0C\u65B0\u589E ${created} \u6761`,
          lastCreatedCount: created
        };
        await saveSyncState(st);
        sendResponse(st);
      }).catch((err) => sendResponse({ lastStatus: "error", lastMessage: String(err) }));
      return true;
    }
  });
}
registerListeners();
