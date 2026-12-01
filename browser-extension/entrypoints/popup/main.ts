const hubUrlInput = document.getElementById('hubUrl') as HTMLInputElement;
const apiTokenInput = document.getElementById('apiToken') as HTMLInputElement;
const intervalInput = document.getElementById('intervalMinutes') as HTMLInputElement;
const syncBtn = document.getElementById('syncBtn') as HTMLButtonElement;
const saveBtn = document.getElementById('saveBtn') as HTMLButtonElement;
const statusBadge = document.getElementById('statusBadge') as HTMLDivElement;
const statusMsg = document.getElementById('statusMsg') as HTMLDivElement;
const statusTime = document.getElementById('statusTime') as HTMLDivElement;
const openHubLink = document.getElementById('openHubLink') as HTMLAnchorElement;

function renderState(st: any) {
  if (!st) return;
  statusMsg.textContent = st.lastMessage || '就绪';
  statusTime.textContent = st.lastSyncAt
    ? `最近检查：${new Date(st.lastSyncAt).toLocaleString()}`
    : '最近检查：从未';

  if (st.lastStatus === 'ok') {
    statusBadge.className = 'status-tag ok';
    statusBadge.textContent = '运行正常';
  } else if (st.lastStatus === 'auth_expired') {
    statusBadge.className = 'status-tag warn';
    statusBadge.textContent = '学习通登录过期';
  } else if (st.lastStatus === 'error') {
    statusBadge.className = 'status-tag err';
    statusBadge.textContent = '连接/采集异常';
  } else {
    statusBadge.className = 'status-tag ok';
    statusBadge.textContent = '待首次同步';
  }
}

async function initPopup() {
  const stored = await chrome.storage.local.get(['extConfig', 'syncState']);
  const cfg = stored.extConfig || {
    hubUrl: 'http://127.0.0.1:8000',
    apiToken: 'campus-hub-local-token',
    intervalMinutes: 20,
  };
  hubUrlInput.value = cfg.hubUrl;
  apiTokenInput.value = cfg.apiToken;
  intervalInput.value = String(cfg.intervalMinutes || 20);
  openHubLink.href = cfg.hubUrl;
  renderState(stored.syncState);
}

syncBtn.addEventListener('click', () => {
  syncBtn.disabled = true;
  syncBtn.textContent = '正在拉取...';
  chrome.runtime.sendMessage({ type: 'SYNC_NOW' }, (st) => {
    syncBtn.disabled = false;
    syncBtn.textContent = '立即同步学习通';
    renderState(st);
  });
});

saveBtn.addEventListener('click', async () => {
  const extConfig = {
    hubUrl: hubUrlInput.value.trim() || 'http://127.0.0.1:8000',
    apiToken: apiTokenInput.value.trim() || 'campus-hub-local-token',
    intervalMinutes: Math.max(5, Number(intervalInput.value) || 20),
  };
  openHubLink.href = extConfig.hubUrl;
  await chrome.storage.local.set({ extConfig });
  saveBtn.textContent = '已保存✓';
  chrome.runtime.sendMessage({ type: 'CONFIG_UPDATED' }, (st) => {
    renderState(st);
    setTimeout(() => {
      saveBtn.textContent = '保存配置';
    }, 1200);
  });
});

initPopup();
