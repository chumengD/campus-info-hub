export const SOURCE_TYPE_LABELS: Record<string, string> = {
  chaoxing: '学习通',
  web: '网站',
  qq_group: 'QQ群',
  wechat_group: '微信群',
  wechat_mp: '公众号',
  dingtalk: '钉钉',
  rss: 'RSS',
  manual: '手动',
};

export const STATUS_LABELS: Record<string, string> = {
  unread: '未读',
  read: '已读',
  done: '已处理',
  saved: '已保存',
};

export function formatShortDateTime(iso: string | null): string {
  if (!iso) return '';
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return iso;
  const hh = String(dt.getHours()).padStart(2, '0');
  const mi = String(dt.getMinutes()).padStart(2, '0');
  return `${formatDateOnly(iso)} ${hh}:${mi}`;
}

/**
 * Date-only formatter (strictly accurate to the day, e.g. 11-18 or 2025-12-30).
 * Used for both collection date and date-only publish timestamps.
 */
export function formatDateOnly(iso: string | null): string {
  if (!iso) return '';
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return iso.slice(0, 10);
  const yyyy = dt.getFullYear();
  const mm = String(dt.getMonth() + 1).padStart(2, '0');
  const dd = String(dt.getDate()).padStart(2, '0');
  return yyyy === new Date().getFullYear() ? `${mm}-${dd}` : `${yyyy}-${mm}-${dd}`;
}

export function formatPublishTime(iso: string | null): string {
  if (!iso) return '';
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return iso;
  const datePart = formatDateOnly(iso);
  const hh = dt.getHours();
  const mi = dt.getMinutes();
  if (hh === 0 && mi === 0) {
    return datePart;
  }
  return `${datePart} ${String(hh).padStart(2, '0')}:${String(mi).padStart(2, '0')}`;
}

export function getDeadlineBadgeInfo(
  iso: string | null,
  hasUncertain: boolean,
): {
  label: string;
  tone: 'overdue' | 'urgent' | 'soon' | 'normal' | 'uncertain' | 'none';
  hoursLeft: number | null;
} {
  if (!iso) {
    if (hasUncertain) {
      return { label: '时间待定', tone: 'uncertain', hoursLeft: null };
    }
    return { label: '', tone: 'none', hoursLeft: null };
  }
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) {
    return { label: '时间待定', tone: 'uncertain', hoursLeft: null };
  }
  const hours = (dt.getTime() - Date.now()) / 3600000;
  if (hours <= 0) {
    return { label: '已截止', tone: 'overdue', hoursLeft: hours };
  }
  const remaining = hours < 1 ? `${Math.ceil(hours * 60)} 分钟`
    : hours < 24 ? `${Math.ceil(hours)} 小时` : `${Math.ceil(hours / 24)} 天`;
  return {
    label: `剩余 ${remaining}截止`,
    tone: hours <= 48 ? 'urgent' : hours <= 168 ? 'soon' : 'normal',
    hoursLeft: hours,
  };
}
