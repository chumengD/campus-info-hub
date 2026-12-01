// Auxiliary DOM scraper when user visits Chaoxing Inbox in Edge
function scanInboxDom() {
  const rows = document.querySelectorAll(
    'li[id], .notice-item, .msg-item, tr[data-id], .dataBody li, ul.list li',
  );
  if (!rows || rows.length === 0) return;

  const captured: Array<{
    id: string;
    uuid?: string;
    title: string;
    content: string;
    sender: string;
    sendTime: string;
  }> = [];

  rows.forEach((row) => {
    const text = (row.textContent || '').replace(/\s+/g, ' ').trim();
    if (
      !text ||
      text.length < 6 ||
      text.includes('回收站') ||
      text.includes('我发出的')
    ) {
      return;
    }
    const rawId =
      row.getAttribute('id') ||
      row.getAttribute('data-id') ||
      row.getAttribute('uuid') ||
      row.getAttribute('onclick') ||
      '';

    const titleEl = row.querySelector('h3, h4, .title, .name, p, a');
    const title = (titleEl?.textContent || text.slice(0, 40)).replace(/\s+/g, ' ').trim();
    if (!title || title === '回收站' || title === '我发出的') return;

    const timeMatch = text.match(/(\d{1,2}-\d{1,2}(?:\([^)]+\))?\s*\d{1,2}:\d{2})/);
    const sendTime = timeMatch ? timeMatch[1].replace(/\([^)]+\)/, ' ') : '';

    const senderMatch = text.match(/发件人[:：]\s*([^\s]+)/);
    const sender = senderMatch ? senderMatch[1] : '学习通知';

    const cleanId = rawId
      ? `cx:dom:${rawId.replace(/\s+/g, '').slice(0, 80)}`
      : `cx:dom:${title}:${sendTime}`;

    captured.push({
      id: cleanId,
      title,
      content: text,
      sender,
      sendTime: sendTime.replace(/\s+/g, ' ').trim(),
    });
  });

  if (captured.length > 0) {
    chrome.runtime.sendMessage({
      type: 'DOM_NOTICES_CAPTURED',
      notices: captured.slice(0, 25),
    });
  }
}

window.setTimeout(scanInboxDom, 2500);
