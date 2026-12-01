import { Modal, ModalTitle } from './ui/Modal';
import React, { useEffect, useState } from 'react';
import {
  AlertTriangle,
  Bookmark,
  Check,
  Edit3,
  ExternalLink,
  Paperclip,
  Save,
  X,
} from 'lucide-react';
import { api } from '../api';
import type { NoticeCard } from '../types';
import {
  formatDateOnly,
  formatPublishTime,
  formatShortDateTime,
  STATUS_LABELS,
} from '../utils/time';

interface Props {
  cardId: number | null;
  onClose: () => void;
  onUpdated: () => void;
}

const CATEGORIES = ['作业', '考试', '教务', '竞赛', '讲座活动', '奖助评优', '其他'];

export const CardDetailDrawer: React.FC<Props> = ({ cardId, onClose, onUpdated }) => {
  const [detail, setDetail] = useState<NoticeCard | null>(null);
  const [loading, setLoading] = useState(false);
  const [editing, setEditing] = useState(false);
  const [saving, setSaving] = useState(false);

  const [editTitle, setEditTitle] = useState('');
  const [editSummary, setEditSummary] = useState('');
  const [editNoticeType, setEditNoticeType] = useState<'actionable' | 'announcement'>('actionable');
  const [editCategory, setEditCategory] = useState('其他');
  const [editDeadline, setEditDeadline] = useState('');

  const loadDetail = async (id: number) => {
    setLoading(true);
    setEditing(false);
    try {
      const data = await api.getCardDetail(id);
      setDetail(data);
      setEditTitle(data.title);
      setEditSummary(data.summary);
      setEditNoticeType(data.notice_type || 'actionable');
      setEditCategory(data.category);
      setEditDeadline(data.primary_deadline ? data.primary_deadline.slice(0, 16) : '');
    } catch (err) {
      console.error(err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (cardId !== null) {
      loadDetail(cardId);
    } else {
      setDetail(null);
    }
  }, [cardId]);

  const handleStatusChange = async (newStatus: 'read' | 'done' | 'saved') => {
    if (!detail) return;
    const updated = await api.patchCard(detail.id, { status: newStatus });
    setDetail({ ...detail, status: updated.status });
    onUpdated();
  };

  const handleSaveEdit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!detail) return;
    setSaving(true);
    try {
      await api.patchCard(detail.id, {
        title: editTitle,
        summary: editSummary,
        notice_type: editNoticeType,
        category: editCategory,
        primary_deadline: editDeadline ? `${editDeadline}:00` : '',
      });
      await loadDetail(detail.id);
      setEditing(false);
      onUpdated();
    } finally {
      setSaving(false);
    }
  };

  const handleResolveRelation = async (
    relId: number,
    action: 'merge_duplicate' | 'apply_update' | 'dismiss',
  ) => {
    await api.resolveRelation(relId, action);
    if (action === 'merge_duplicate') {
      onUpdated();
      onClose();
      return;
    }
    if (detail) {
      await loadDetail(detail.id);
    }
    onUpdated();
  };

  const paragraphs = (detail?.raw_message?.raw_content || '')
    .split(/\n{2,}|\r?\n/)
    .map((p) => p.trim())
    .filter(Boolean);

  return (
    <Modal open={cardId !== null} onClose={onClose} drawer>
      <ModalTitle className="sr-only">通知详情</ModalTitle>
      {/* Top Action Bar */}
      <div className="px-6 py-3.5 border-b border-slate-200 flex items-center justify-between gap-3">
        <div className="flex items-center gap-2 text-xs">
          {detail && (
            <>
              <span className="px-2 py-1 rounded bg-slate-100 text-slate-600 font-medium">
                {STATUS_LABELS[detail.status] || detail.status}
              </span>

              <button
                type="button"
                onClick={() => handleStatusChange(detail.status === 'done' ? 'read' : 'done')}
                className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border cursor-pointer transition ${
                  detail.status === 'done'
                    ? 'bg-slate-900 text-white border-slate-900'
                    : 'border-slate-200 text-slate-700 hover:bg-slate-50'
                }`}
              >
                <Check className="w-3.5 h-3.5" />
                {detail.status === 'done' ? '已处理' : '标为已处理'}
              </button>

              <button
                type="button"
                onClick={() => handleStatusChange(detail.status === 'saved' ? 'read' : 'saved')}
                className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border cursor-pointer transition ${
                  detail.status === 'saved'
                    ? 'bg-blue-600 text-white border-blue-600'
                    : 'border-slate-200 text-slate-700 hover:bg-slate-50'
                }`}
              >
                <Bookmark
                  className="w-3.5 h-3.5"
                  fill={detail.status === 'saved' ? 'currentColor' : 'none'}
                />
                {detail.status === 'saved' ? '已永久保存' : '保存'}
              </button>

              <button
                type="button"
                onClick={() => setEditing(!editing)}
                className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border cursor-pointer ${
                  editing
                    ? 'bg-slate-100 border-slate-300 text-slate-900'
                    : 'border-slate-200 text-slate-600 hover:bg-slate-50'
                }`}
              >
                <Edit3 className="w-3.5 h-3.5" />
                编辑
              </button>
            </>
          )}
        </div>

        <div className="flex items-center gap-2">
          {detail?.raw_message?.source_url && (
            <a
              href={detail.raw_message.source_url}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs text-blue-600 hover:bg-blue-50"
            >
              原网页
              <ExternalLink className="w-3.5 h-3.5" />
            </a>
          )}
          <button
            type="button"
            onClick={onClose}
            aria-label="关闭通知详情"
            className="p-1.5 rounded-lg text-slate-400 hover:bg-slate-100 cursor-pointer"
          >
            <X className="w-5 h-5" />
          </button>
        </div>
      </div>

      {/* Comfortable Reader Body */}
      <div className="flex-1 overflow-y-auto px-6 sm:px-10 py-7 space-y-6">
        {loading || !detail ? (
          <div className="text-sm text-slate-400 py-14 text-center">加载中...</div>
        ) : (
          <>
            {/* Article Title & Metadata */}
            <header className="space-y-2.5 border-b border-slate-100 pb-5">
              <h1 className="text-xl font-bold text-slate-900 leading-relaxed">{detail.title}</h1>

              <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 text-xs text-slate-400">
                <span className="text-slate-600 font-medium">
                  {detail.school_tag} · {detail.channel_name}
                </span>
                {detail.published_at && <span>发布：{formatPublishTime(detail.published_at)}</span>}
                {detail.primary_deadline && detail.notice_type !== 'announcement' && (
                  <span className="text-rose-600 font-medium">
                    截止：{formatShortDateTime(detail.primary_deadline)}
                  </span>
                )}
                <span>采集：{formatDateOnly(detail.collected_at || detail.created_at)}</span>
              </div>

              {/* Attachments directly accessible at top */}
              {detail.raw_message && detail.raw_message.attachments.length > 0 && (
                <div className="pt-2 flex flex-wrap gap-2">
                  {detail.raw_message.attachments.map((att, idx) =>
                    att.url ? (
                      <a
                        key={idx}
                        href={att.url}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-100 hover:bg-blue-50 text-slate-700 hover:text-blue-700 text-xs transition"
                      >
                        <Paperclip className="w-3.5 h-3.5 shrink-0" />
                        <span>{att.name}</span>
                      </a>
                    ) : (
                      <span
                        key={idx}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-100 text-slate-500 text-xs"
                      >
                        <Paperclip className="w-3.5 h-3.5 shrink-0" />
                        <span>{att.name}（请在原群查看）</span>
                      </span>
                    ),
                  )}
                </div>
              )}
            </header>

            {/* Pending Duplicate / Update Banner (only if present) */}
            {detail.relations
              .filter((r) => r.resolution === 'pending')
              .map((rel) => (
                <div
                  key={rel.id}
                  className="rounded-xl border border-amber-200 bg-amber-50/60 p-4 text-xs space-y-2.5"
                >
                  <div className="font-medium text-slate-900 flex items-center gap-1.5">
                    <AlertTriangle className="w-4 h-4 text-amber-600 shrink-0" />
                    <span>{rel.diff_note || '检测到关联通知'}</span>
                  </div>
                  {rel.peer_card && (
                    <div className="text-slate-600">
                      关联条目（{rel.peer_card.channel_name}）：{rel.peer_card.title}
                    </div>
                  )}
                  <div className="flex flex-wrap gap-2">
                    {rel.relation_type === 'update_candidate' && (
                      <button
                        type="button"
                        onClick={() => handleResolveRelation(rel.id, 'apply_update')}
                        className="px-3 py-1.5 rounded-lg bg-slate-900 text-white font-medium cursor-pointer"
                      >
                        更新原事项截止时间
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => handleResolveRelation(rel.id, 'merge_duplicate')}
                      className="px-3 py-1.5 rounded-lg bg-slate-800 text-white font-medium cursor-pointer"
                    >
                      删除当前重复项
                    </button>
                    <button
                      type="button"
                      onClick={() => handleResolveRelation(rel.id, 'dismiss')}
                      className="px-3 py-1.5 rounded-lg bg-white border border-slate-300 text-slate-600 cursor-pointer"
                    >
                      忽略
                    </button>
                  </div>
                </div>
              ))}

            {/* Collapsible Edit Form (only visible when user clicks 编辑) */}
            {editing && (
              <form
                onSubmit={handleSaveEdit}
                className="bg-slate-50 rounded-xl border border-slate-200 p-4 space-y-3"
              >
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                  <div className="sm:col-span-3">
                    <label htmlFor="detail-editTitle" className="block text-xs text-slate-500 mb-1">
                      标题
                    </label>
                    <input
                      id="detail-editTitle"
                      type="text"
                      value={editTitle}
                      onChange={(e) => setEditTitle(e.target.value)}
                      className="w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm"
                    />
                  </div>
                  <div>
                    <label
                      htmlFor="detail-editNoticeType"
                      className="block text-xs text-slate-500 mb-1"
                    >
                      性质
                    </label>
                    <select
                      id="detail-editNoticeType"
                      value={editNoticeType}
                      onChange={(e) =>
                        setEditNoticeType(e.target.value as 'actionable' | 'announcement')
                      }
                      className="w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs"
                    >
                      <option value="actionable">需处理事项</option>
                      <option value="announcement">单纯公示声明</option>
                    </select>
                  </div>
                  <div>
                    <label
                      htmlFor="detail-editCategory"
                      className="block text-xs text-slate-500 mb-1"
                    >
                      分类
                    </label>
                    <select
                      id="detail-editCategory"
                      value={editCategory}
                      onChange={(e) => setEditCategory(e.target.value)}
                      className="w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs"
                    >
                      {CATEGORIES.map((c) => (
                        <option key={c} value={c}>
                          {c}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <label
                      htmlFor="detail-editDeadline"
                      className="block text-xs text-slate-500 mb-1"
                    >
                      截止时间
                    </label>
                    <input
                      id="detail-editDeadline"
                      type="datetime-local"
                      value={editDeadline}
                      onChange={(e) => setEditDeadline(e.target.value)}
                      className="w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                    />
                  </div>
                  <div className="sm:col-span-3">
                    <label
                      htmlFor="detail-editSummary"
                      className="block text-xs text-slate-500 mb-1"
                    >
                      摘要
                    </label>
                    <textarea
                      id="detail-editSummary"
                      rows={2}
                      value={editSummary}
                      onChange={(e) => setEditSummary(e.target.value)}
                      className="w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs"
                    />
                  </div>
                </div>
                <div className="flex justify-end gap-2">
                  <button
                    type="button"
                    onClick={() => setEditing(false)}
                    className="px-3 py-1.5 rounded-lg border border-slate-300 text-xs text-slate-600 cursor-pointer"
                  >
                    取消
                  </button>
                  <button
                    type="submit"
                    disabled={saving}
                    className="inline-flex items-center gap-1 px-3.5 py-1.5 rounded-lg bg-slate-900 text-white text-xs font-medium cursor-pointer"
                  >
                    <Save className="w-3.5 h-3.5" />
                    保存
                  </button>
                </div>
              </form>
            )}

            {/* Clean, High-Readability Original Notice Reader */}
            {detail.raw_message && (
              <article className="notice-reader">
                {detail.raw_message.raw_html ? (
                  <div dangerouslySetInnerHTML={{ __html: detail.raw_message.raw_html }} />
                ) : (
                  paragraphs.map((para, idx) => <p key={idx}>{para}</p>)
                )}
              </article>
            )}
          </>
        )}
      </div>
    </Modal>
  );
};
