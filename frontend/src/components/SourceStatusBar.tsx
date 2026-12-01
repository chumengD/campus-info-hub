import React from 'react';
import { AlertTriangle } from 'lucide-react';
import type { SourceChannel } from '../types';

interface Props {
  sources: SourceChannel[];
  onClickSource: () => void;
}

/**
 * Minimalist alert bar: completely hidden when channels are normal/idle.
 * Only appears when an enabled channel actually requires user attention (auth_expired / error).
 */
export const SourceStatusBar: React.FC<Props> = ({ sources, onClickSource }) => {
  const broken = sources.filter(
    (ch) => ch.enabled && (ch.status === 'auth_expired' || ch.status === 'error'),
  );

  if (broken.length === 0) return null;

  return (
    <div className="bg-amber-50 border-b border-amber-200 px-4 py-2">
      <div className="max-w-5xl mx-auto flex items-center justify-between gap-3 text-xs text-amber-900">
        <div className="flex items-center gap-2 min-w-0">
          <AlertTriangle className="w-3.5 h-3.5 text-amber-600 shrink-0" />
          <span className="truncate">
            渠道异常需处理：
            {broken
              .map(
                (b) =>
                  `${b.name}（${b.status === 'auth_expired' ? '登录已过期' : '抓取失败'}）`,
              )
              .join('、')}
          </span>
        </div>
        <button
          type="button"
          onClick={onClickSource}
          className="shrink-0 font-medium underline hover:text-amber-700 cursor-pointer"
        >
          查看详情
        </button>
      </div>
    </div>
  );
};
