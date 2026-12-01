import { NoticeContextMenu } from './NoticeContextMenu';
import React from 'react';
import { Bookmark, Check, Trash2 } from 'lucide-react';
import type { NoticeCard } from '../types';
import {
  formatDateOnly,
  formatPublishTime,
  formatShortDateTime,
  getDeadlineBadgeInfo,
  SOURCE_TYPE_LABELS,
} from '../utils/time';

interface Props {
  card: NoticeCard;
  hideSourceMeta?: boolean;
  onSelect: (card: NoticeCard) => void;
  onQuickPatch: (card: NoticeCard, patch: Record<string, any>) => void;
  onDelete: (card: NoticeCard) => void;
}

export const NoticeCardItem: React.FC<Props> = ({
  card,
  hideSourceMeta = false,
  onSelect,
  onQuickPatch,
  onDelete,
}) => {
  const isDone = card.status === 'done';
  const isSaved = card.status === 'saved';
  const isUnread = card.status === 'unread';
  const isAnnouncement = card.notice_type === 'announcement';

  const dlInfo = isAnnouncement
    ? { label: '', tone: 'none' as const, hoursLeft: null }
    : getDeadlineBadgeInfo(card.primary_deadline, card.has_uncertain_time);

  const hasPendingUpdate = card.relations.some(
    (r) => r.resolution === 'pending' && r.relation_type === 'update_candidate',
  );
  const hasPendingDup = card.relations.some(
    (r) => r.resolution === 'pending' && r.relation_type === 'duplicate_candidate',
  );

  const pubStr = formatPublishTime(card.published_at);
  const colStr = formatDateOnly(card.collected_at || card.created_at);

  const dlBadgeStyle: Record<string, string> = {
    overdue: 'text-slate-400 bg-slate-100',
    urgent: 'text-rose-700 bg-rose-50 border border-rose-200 font-semibold',
    soon: 'text-amber-800 bg-amber-50 border border-amber-200 font-medium',
    normal: 'text-slate-600 bg-slate-100',
    uncertain: 'text-amber-700 bg-amber-50/70',
    none: '',
  };

  return (
    <NoticeContextMenu card={card} onPatch={onQuickPatch} onDelete={onDelete}>
      <article
        className={`group relative bg-white px-4 py-3 transition hover:bg-slate-50/70 cursor-pointer ${
          isDone ? 'opacity-55' : ''
        } ${hasPendingUpdate ? 'bg-amber-50/30' : ''}`}
      >
        <div className="flex items-start gap-3">
          <button
            type="button"
            title={isDone ? '取消已处理' : '标为已处理'}
            onClick={(e) => {
              e.stopPropagation();
              onQuickPatch(card, { status: isDone ? 'read' : 'done' });
            }}
            className={`relative z-10 mt-0.5 w-4 h-4 rounded-full border flex items-center justify-center shrink-0 transition cursor-pointer ${
              isDone
                ? 'bg-slate-800 border-slate-800 text-white'
                : 'border-slate-300 hover:border-slate-500 text-transparent'
            }`}
          >
            <Check className="w-2.5 h-2.5" strokeWidth={3} />
          </button>

          <div className="flex-1 min-w-0">
            <div className="flex items-start justify-between gap-3">
              <h3
                className={`min-w-0 break-words text-[14.5px] leading-snug text-slate-900 flex items-center gap-1.5 ${
                  isUnread ? 'font-semibold' : 'font-medium'
                } ${isDone ? 'line-through text-slate-500' : ''}`}
              >
                {isUnread && (
                  <span className="w-1.5 h-1.5 rounded-full bg-blue-600 shrink-0" title="未读" />
                )}
                <button
                  type="button"
                  onClick={() => onSelect(card)}
                  className="text-left after:absolute after:inset-0"
                >
                  {card.title}
                </button>
              </h3>

              {dlInfo.label && (
                <span
                  className={`shrink-0 px-2 py-0.5 rounded text-xs ${dlBadgeStyle[dlInfo.tone]}`}
                >
                  {dlInfo.label}
                </span>
              )}
            </div>

            {card.summary && card.summary !== card.title && (
              <p className="mt-1 text-xs text-slate-500 line-clamp-1 leading-relaxed">
                {card.summary}
              </p>
            )}

            <div className="mt-1.5 flex flex-wrap items-center justify-end gap-x-3 gap-y-1 text-[11px] text-slate-400">
              <div className="mr-auto flex min-w-0 flex-wrap items-center gap-1.5">
                {!hideSourceMeta && (
                  <span className="truncate">
                    {card.school_tag} ·{' '}
                    {card.channel_name || SOURCE_TYPE_LABELS[card.source_type] || card.source_type}
                  </span>
                )}
                {hasPendingUpdate && (
                  <span className="px-2 py-0.5 rounded bg-amber-100 text-amber-900 font-medium">
                    时间变更
                  </span>
                )}
                {!hasPendingUpdate && hasPendingDup && (
                  <span className="px-2 py-0.5 rounded bg-slate-100 text-slate-600">疑似重复</span>
                )}
                {isSaved && (
                  <span className="px-2 py-0.5 rounded bg-blue-50 text-blue-700">已保存</span>
                )}
                {isAnnouncement && (
                  <span className="px-2 py-0.5 rounded bg-slate-100 text-slate-500">公示</span>
                )}
              </div>
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                {pubStr && <span>发布 {pubStr}</span>}
                {dlInfo.hoursLeft !== null && (
                  <span>截止 {formatShortDateTime(card.primary_deadline)}</span>
                )}
                {colStr && <span>采集 {colStr}</span>}

                <div
                  className={`relative z-10 flex items-center gap-1 transition ${
                    isSaved
                      ? 'opacity-100'
                      : 'opacity-0 group-hover:opacity-100 group-focus-within:opacity-100'
                  }`}
                  onClick={(e) => e.stopPropagation()}
                >
                  <button
                    type="button"
                    title={isSaved ? '取消保存' : '保存通知（永久保留）'}
                    onClick={() => onQuickPatch(card, { status: isSaved ? 'read' : 'saved' })}
                    className={`p-0.5 rounded cursor-pointer ${
                      isSaved ? 'text-blue-600' : 'text-slate-400 hover:text-blue-600'
                    }`}
                  >
                    <Bookmark className="w-3.5 h-3.5" fill={isSaved ? 'currentColor' : 'none'} />
                  </button>
                  <button
                    type="button"
                    title="删除"
                    onClick={() => onDelete(card)}
                    className="p-0.5 rounded text-slate-400 hover:text-rose-600 cursor-pointer"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>
            </div>
          </div>
        </div>
      </article>
    </NoticeContextMenu>
  );
};
