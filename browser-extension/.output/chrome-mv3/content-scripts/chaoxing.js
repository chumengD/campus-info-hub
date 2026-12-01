"use strict";
(() => {
  // entrypoints/chaoxing.content.ts
  function scanInboxDom() {
    const rows = document.querySelectorAll(
      "li[id], .notice-item, .msg-item, tr[data-id], .dataBody li, ul.list li"
    );
    if (!rows || rows.length === 0) return;
    const captured = [];
    rows.forEach((row) => {
      const text = (row.textContent || "").replace(/\s+/g, " ").trim();
      if (!text || text.length < 6 || text.includes("\u56DE\u6536\u7AD9") || text.includes("\u6211\u53D1\u51FA\u7684")) {
        return;
      }
      const rawId = row.getAttribute("id") || row.getAttribute("data-id") || row.getAttribute("uuid") || row.getAttribute("onclick") || "";
      const titleEl = row.querySelector("h3, h4, .title, .name, p, a");
      const title = (titleEl?.textContent || text.slice(0, 40)).replace(/\s+/g, " ").trim();
      if (!title || title === "\u56DE\u6536\u7AD9" || title === "\u6211\u53D1\u51FA\u7684") return;
      const timeMatch = text.match(/(\d{1,2}-\d{1,2}(?:\([^)]+\))?\s*\d{1,2}:\d{2})/);
      const sendTime = timeMatch ? timeMatch[1].replace(/\([^)]+\)/, " ") : "";
      const senderMatch = text.match(/发件人[:：]\s*([^\s]+)/);
      const sender = senderMatch ? senderMatch[1] : "\u5B66\u4E60\u901A\u77E5";
      const cleanId = rawId ? `cx:dom:${rawId.replace(/\s+/g, "").slice(0, 80)}` : `cx:dom:${title}:${sendTime}`;
      captured.push({
        id: cleanId,
        title,
        content: text,
        sender,
        sendTime: sendTime.replace(/\s+/g, " ").trim()
      });
    });
    if (captured.length > 0) {
      chrome.runtime.sendMessage({
        type: "DOM_NOTICES_CAPTURED",
        notices: captured.slice(0, 25)
      });
    }
  }
  window.setTimeout(scanInboxDom, 2500);
})();
