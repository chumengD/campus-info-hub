export interface ExtConfig {
  hubUrl: string;
  apiToken: string;
  intervalMinutes: number;
}

export interface SyncState {
  lastSyncAt: string | null;
  lastStatus: 'idle' | 'ok' | 'auth_expired' | 'error';
  lastMessage: string;
  lastCreatedCount: number;
}

const DEFAULT_CONFIG: ExtConfig = {
  hubUrl: 'http://127.0.0.1:8000',
  apiToken: 'campus-hub-local-token',
  intervalMinutes: 20,
};

const ALARM_NAME = 'campus-hub-chaoxing-sync';

async function getConfig(): Promise<ExtConfig> {
  const stored = await chrome.storage.local.get(['extConfig']);
  return { ...DEFAULT_CONFIG, ...(stored.extConfig || {}) };
}

async function saveSyncState(state: SyncState): Promise<void> {
  await chrome.storage.local.set({ syncState: state });
}

function stripHtml(html: string): string {
  return (html || '')
    .replace(/<br\s*\/?>/gi, '\n')
    .replace(/<\/p>/gi, '\n')
    .replace(/<[^>]+>/g, ' ')
    .replace(/&nbsp;/gi, ' ')
    .replace(/&lt;/gi, '<')
    .replace(/&gt;/gi, '>')
    .replace(/&amp;/gi, '&')
    .replace(/[ \t]+/g, ' ')
    .replace(/\n\s*\n/g, '\n')
    .trim();
}

async function reportHeartbeat(
  cfg: ExtConfig,
  status: 'ok' | 'auth_expired' | 'error',
  error?: string,
  checkedCount = 0,
): Promise<void> {
  const base = cfg.hubUrl.replace(/\/+$/, '');
  await fetch(`${base}/api/ingest/chaoxing/heartbeat`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'X-API-Token': cfg.apiToken,
    },
    body: JSON.stringify({ status, error, checked_count: checkedCount }),
  });
}

async function pushCandidateNotices(
  cfg: ExtConfig,
  rawList: Array<{
    id: string;
    uuid?: string;
    title: string;
    content: string;
    sender: string;
    sendTime: string;
    attachments?: Array<{ name: string; url: string; kind: string }>;
  }>,
): Promise<{ created: number; checked: number }> {
  const base = cfg.hubUrl.replace(/\/+$/, '');
  if (rawList.length === 0) {
    await reportHeartbeat(cfg, 'ok', undefined, 0);
    return { created: 0, checked: 0 };
  }

  const checkResp = await fetch(`${base}/api/ingest/chaoxing/check-ids`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'X-API-Token': cfg.apiToken,
    },
    body: JSON.stringify({ ids: rawList.map((n) => n.id) }),
  });
  if (!checkResp.ok) {
    throw new Error(`后端鉴权或连接失败 (HTTP ${checkResp.status})`);
  }
  const { missing_ids: missingIds = [] } = await checkResp.json();
  const missingSet = new Set<string>(missingIds);

  if (missingSet.size === 0) {
    await reportHeartbeat(cfg, 'ok', undefined, rawList.length);
    return { created: 0, checked: rawList.length };
  }

  const batchItems = [];
  for (const item of rawList) {
    if (!missingSet.has(item.id)) continue;

    let fullContent = item.content;
    // Prefer list body directly to avoid clearing unread red dots!
    // Only request detail endpoint if list response omitted or truncated the notice body.
    if ((!fullContent || fullContent.length < 12 || fullContent.endsWith('...')) && item.uuid) {
      try {
        const detailBody = new URLSearchParams({
          id: item.id.replace(/^cx:/, ''),
          noticeId: item.uuid,
          uuid: item.uuid,
        });
        const dResp = await fetch('https://notice.chaoxing.com/pc/notice/getNoticeDetail', {
          method: 'POST',
          credentials: 'include',
          headers: { 'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8' },
          body: detailBody.toString(),
        });
        if (dResp.ok) {
          const dText = await dResp.text();
          try {
            const dj = JSON.parse(dText);
            const detailObj = dj.notice || dj.data || dj;
            const extracted = stripHtml(
              detailObj.completeContent || detailObj.content || detailObj.noticeContent || '',
            );
            if (extracted.length > fullContent.length) {
              fullContent = extracted;
            }
          } catch {
            const stripped = stripHtml(dText);
            if (stripped.length > fullContent.length && stripped.length < 10000) {
              fullContent = stripped;
            }
          }
        }
      } catch {
        // Keep list content as fallback
      }
    }

    batchItems.push({
      external_id: item.id,
      title: item.title || '学习通通知',
      content: fullContent || item.title,
      sender_name: item.sender || '学习通知',
      source_url: 'https://i.mooc.chaoxing.com/space/index',
      published_at: item.sendTime || null,
      attachments: item.attachments || [],
    });
  }

  const pushResp = await fetch(`${base}/api/ingest/chaoxing/batch`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'X-API-Token': cfg.apiToken,
    },
    body: JSON.stringify({ items: batchItems }),
  });
  if (!pushResp.ok) {
    throw new Error(`推送通知批次失败 (HTTP ${pushResp.status})`);
  }
  const pushJson = await pushResp.json();
  return { created: pushJson.created || 0, checked: rawList.length };
}

async function runBackgroundChaoxingSync(): Promise<SyncState> {
  const cfg = await getConfig();
  const nowIso = new Date().toISOString();

  try {
    // Attempt 1: Chaoxing PC Notice JSON list API (uses existing browser cookies silently)
    const form = new URLSearchParams({
      type: '2',
      notice_type: '2',
      lastValue: '',
      folderUUID: '',
      kw: '',
    });

    const resp = await fetch('https://notice.chaoxing.com/pc/notice/getNoticeList', {
      method: 'POST',
      credentials: 'include',
      headers: {
        'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8',
        Accept: 'application/json, text/plain, */*',
      },
      body: form.toString(),
    });

    if (
      resp.url.includes('passport2.chaoxing.com') ||
      resp.url.includes('/login') ||
      resp.status === 401 ||
      resp.status === 403
    ) {
      chrome.action.setBadgeText({ text: 'EXP' });
      chrome.action.setBadgeBackgroundColor({ color: '#d97706' });
      await reportHeartbeat(cfg, 'auth_expired', '学习通登录态已失效，请在浏览器重新登录学习通');
      const st: SyncState = {
        lastSyncAt: nowIso,
        lastStatus: 'auth_expired',
        lastMessage: '学习通 Cookie 已过期，请打开学习通网页重新登录',
        lastCreatedCount: 0,
      };
      await saveSyncState(st);
      return st;
    }

    const rawText = await resp.text();
    if (rawText.includes('passport2.chaoxing.com/login') || rawText.includes('用户登录')) {
      chrome.action.setBadgeText({ text: 'EXP' });
      chrome.action.setBadgeBackgroundColor({ color: '#d97706' });
      await reportHeartbeat(cfg, 'auth_expired', '学习通未登录或会话已过期');
      const st: SyncState = {
        lastSyncAt: nowIso,
        lastStatus: 'auth_expired',
        lastMessage: '学习通未登录，请登录 i.mooc.chaoxing.com',
        lastCreatedCount: 0,
      };
      await saveSyncState(st);
      return st;
    }

    let rawNotices: any[] = [];
    try {
      const json = JSON.parse(rawText);
      if (json.status === false && String(json.msg || '').includes('登录')) {
        throw new Error('AUTH_EXPIRED');
      }
      rawNotices =
        json.notices?.list ||
        json.notices ||
        json.noticeList ||
        json.data?.list ||
        json.list ||
        [];
    } catch (e: any) {
      if (e?.message === 'AUTH_EXPIRED') {
        chrome.action.setBadgeText({ text: 'EXP' });
        chrome.action.setBadgeBackgroundColor({ color: '#d97706' });
        await reportHeartbeat(cfg, 'auth_expired', '学习通接口返回未登录');
        const st: SyncState = {
          lastSyncAt: nowIso,
          lastStatus: 'auth_expired',
          lastMessage: '学习通登录已过期，请重新登录',
          lastCreatedCount: 0,
        };
        await saveSyncState(st);
        return st;
      }
    }

    const normalized = (Array.isArray(rawNotices) ? rawNotices : []).slice(0, 25).map((n: any) => {
      const rawId = String(n.id || n.idNotice || n.uuid || n.iduuid || '');
      const uuid = String(n.uuid || n.iduuid || n.noticeId || '');
      const title = stripHtml(String(n.title || n.noticeTitle || '学习通通知'));
      const content = stripHtml(
        String(n.completeContent || n.content || n.summary || n.title || ''),
      );
      const sender = String(n.createrName || n.sendName || n.senderName || '学习通知');
      const sendTime = String(n.sendTime || n.createTime || '');

      const atts: Array<{ name: string; url: string; kind: string }> = [];
      if (Array.isArray(n.attachment)) {
        n.attachment.forEach((a: any) => {
          if (a?.name) {
            atts.push({ name: String(a.name), url: String(a.url || ''), kind: 'file' });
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
        attachments: atts,
      };
    });

    const { created, checked } = await pushCandidateNotices(cfg, normalized);
    chrome.action.setBadgeText({ text: '' });
    const st: SyncState = {
      lastSyncAt: nowIso,
      lastStatus: 'ok',
      lastMessage: `同步成功：检查 ${checked} 条，新增入库 ${created} 条`,
      lastCreatedCount: created,
    };
    await saveSyncState(st);
    return st;
  } catch (err: any) {
    chrome.action.setBadgeText({ text: 'ERR' });
    chrome.action.setBadgeBackgroundColor({ color: '#e11d48' });
    try {
      await reportHeartbeat(cfg, 'error', err?.message || '扩展同步异常');
    } catch {
      // Backend might be offline
    }
    const st: SyncState = {
      lastSyncAt: nowIso,
      lastStatus: 'error',
      lastMessage: `异常：${err?.message || '请确认本地后端 127.0.0.1:8000 已启动'}`,
      lastCreatedCount: 0,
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
    if (msg?.type === 'SYNC_NOW') {
      runBackgroundChaoxingSync().then((st) => sendResponse(st));
      return true;
    }
    if (msg?.type === 'CONFIG_UPDATED') {
      scheduleAlarm().then(() => runBackgroundChaoxingSync().then((st) => sendResponse(st)));
      return true;
    }
    if (msg?.type === 'DOM_NOTICES_CAPTURED' && Array.isArray(msg.notices)) {
      getConfig()
        .then((cfg) => pushCandidateNotices(cfg, msg.notices))
        .then(async ({ created, checked }) => {
          chrome.action.setBadgeText({ text: '' });
          const st: SyncState = {
            lastSyncAt: new Date().toISOString(),
            lastStatus: 'ok',
            lastMessage: `页面辅助采集：检查 ${checked} 条，新增 ${created} 条`,
            lastCreatedCount: created,
          };
          await saveSyncState(st);
          sendResponse(st);
        })
        .catch((err) => sendResponse({ lastStatus: 'error', lastMessage: String(err) }));
      return true;
    }
  });
}

registerListeners();
