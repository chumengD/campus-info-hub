// entrypoints/popup/main.ts
var hubUrlInput = document.getElementById("hubUrl");
var apiTokenInput = document.getElementById("apiToken");
var intervalInput = document.getElementById("intervalMinutes");
var syncBtn = document.getElementById("syncBtn");
var saveBtn = document.getElementById("saveBtn");
var statusBadge = document.getElementById("statusBadge");
var statusMsg = document.getElementById("statusMsg");
var statusTime = document.getElementById("statusTime");
var openHubLink = document.getElementById("openHubLink");
function renderState(st) {
  if (!st) return;
  statusMsg.textContent = st.lastMessage || "\u5C31\u7EEA";
  statusTime.textContent = st.lastSyncAt ? `\u6700\u8FD1\u68C0\u67E5\uFF1A${new Date(st.lastSyncAt).toLocaleString()}` : "\u6700\u8FD1\u68C0\u67E5\uFF1A\u4ECE\u672A";
  if (st.lastStatus === "ok") {
    statusBadge.className = "status-tag ok";
    statusBadge.textContent = "\u8FD0\u884C\u6B63\u5E38";
  } else if (st.lastStatus === "auth_expired") {
    statusBadge.className = "status-tag warn";
    statusBadge.textContent = "\u5B66\u4E60\u901A\u767B\u5F55\u8FC7\u671F";
  } else if (st.lastStatus === "error") {
    statusBadge.className = "status-tag err";
    statusBadge.textContent = "\u8FDE\u63A5/\u91C7\u96C6\u5F02\u5E38";
  } else {
    statusBadge.className = "status-tag ok";
    statusBadge.textContent = "\u5F85\u9996\u6B21\u540C\u6B65";
  }
}
async function initPopup() {
  const stored = await chrome.storage.local.get(["extConfig", "syncState"]);
  const cfg = stored.extConfig || {
    hubUrl: "http://127.0.0.1:8000",
    apiToken: "campus-hub-local-token",
    intervalMinutes: 20
  };
  hubUrlInput.value = cfg.hubUrl;
  apiTokenInput.value = cfg.apiToken;
  intervalInput.value = String(cfg.intervalMinutes || 20);
  openHubLink.href = cfg.hubUrl;
  renderState(stored.syncState);
}
syncBtn.addEventListener("click", () => {
  syncBtn.disabled = true;
  syncBtn.textContent = "\u6B63\u5728\u62C9\u53D6...";
  chrome.runtime.sendMessage({ type: "SYNC_NOW" }, (st) => {
    syncBtn.disabled = false;
    syncBtn.textContent = "\u7ACB\u5373\u540C\u6B65\u5B66\u4E60\u901A";
    renderState(st);
  });
});
saveBtn.addEventListener("click", async () => {
  const extConfig = {
    hubUrl: hubUrlInput.value.trim() || "http://127.0.0.1:8000",
    apiToken: apiTokenInput.value.trim() || "campus-hub-local-token",
    intervalMinutes: Math.max(5, Number(intervalInput.value) || 20)
  };
  openHubLink.href = extConfig.hubUrl;
  await chrome.storage.local.set({ extConfig });
  saveBtn.textContent = "\u5DF2\u4FDD\u5B58\u2713";
  chrome.runtime.sendMessage({ type: "CONFIG_UPDATED" }, (st) => {
    renderState(st);
    setTimeout(() => {
      saveBtn.textContent = "\u4FDD\u5B58\u914D\u7F6E";
    }, 1200);
  });
});
initPopup();
