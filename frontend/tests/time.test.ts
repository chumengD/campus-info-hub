import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { formatPublishTime, formatShortDateTime, getDeadlineBadgeInfo } from '../src/utils/time';

describe('截止信息', () => {
  beforeEach(() => vi.useFakeTimers().setSystemTime(new Date(2026, 10, 18, 12)));
  afterEach(() => {
    vi.useRealTimers();
  });

  it.each([
    [null, false, '', 'none'],
    [null, true, '时间待定', 'uncertain'],
    ['无效日期', false, '时间待定', 'uncertain'],
    ['2026-11-18T12:00', false, '已截止', 'overdue'],
    ['2026-11-18T12:10', false, '剩余 10 分钟截止', 'urgent'],
    ['2026-11-20T12:00', false, '剩余 2 天截止', 'urgent'],
    ['2026-11-21T12:00', false, '剩余 3 天截止', 'soon'],
    ['2026-11-26T12:00', false, '剩余 8 天截止', 'normal'],
  ] as const)('将 %s 显示为 %s 对应的提醒', (deadline, uncertain, label, tone) => {
    expect(getDeadlineBadgeInfo(deadline, uncertain)).toMatchObject({ label, tone });
  });

  it('保留午夜截止时刻及跨年日期', () => {
    expect(formatPublishTime('2026-11-18T00:00')).toBe('11-18');
    expect(formatShortDateTime('2027-01-01T00:00')).toBe('2027-01-01 00:00');
  });
});
