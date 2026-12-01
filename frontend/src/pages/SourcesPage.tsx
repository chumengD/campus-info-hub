import * as Switch from '@radix-ui/react-switch';
import { SourceFormDialog } from '../components/SourceFormDialog';
import React, { useMemo, useState } from 'react';
import {
  ChevronDown,
  ChevronRight,
  Edit2,
  ExternalLink,
  FolderPlus,
  Plus,
  RefreshCw,
  Trash2,
} from 'lucide-react';
import { api } from '../api';
import type { SourceCategory, SourceChannel } from '../types';
import { formatDateOnly, SOURCE_TYPE_LABELS } from '../utils/time';

interface Props {
  categories: SourceCategory[];
  sources: SourceChannel[];
  groupBufferPending: number;
  onRefresh: () => void;
}

export const SourcesPage: React.FC<Props> = ({
  categories,
  sources,
  groupBufferPending,
  onRefresh,
}) => {
  // Categories start collapsed by default so the page stays compact without long scrolling!
  const [expandedCats, setExpandedCats] = useState<Set<string>>(new Set());
  const [syncingKey, setSyncingKey] = useState<string | number | null>(null);
  const [toast, setToast] = useState('');

  // Category Create / Rename states
  const [addingCat, setAddingCat] = useState(false);
  const [newCatName, setNewCatName] = useState('');
  const [renamingCatId, setRenamingCatId] = useState<number | null>(null);
  const [renameCatValue, setRenameCatValue] = useState('');

  // Source Create / Edit modal state
  const [sourceForm, setSourceForm] = useState<{
    category: string;
    editingSource?: SourceChannel;
  } | null>(null);

  const groupedByCat = useMemo(() => {
    const map = new Map<string, SourceChannel[]>();
    categories.forEach((c) => map.set(c.name, []));
    sources.forEach((s) => {
      const tag = s.school_tag || '通用';
      if (!map.has(tag)) map.set(tag, []);
      map.get(tag)!.push(s);
    });
    return map;
  }, [categories, sources]);

  const toggleExpand = (catName: string) => {
    const next = new Set(expandedCats);
    if (next.has(catName)) next.delete(catName);
    else next.add(catName);
    setExpandedCats(next);
  };

  const expandAll = () => setExpandedCats(new Set(categories.map((c) => c.name)));
  const collapseAll = () => setExpandedCats(new Set());

  const handleCreateCategory = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newCatName.trim()) return;
    try {
      await api.createCategory(newCatName.trim());
      setNewCatName('');
      setAddingCat(false);
      onRefresh();
    } catch (err: any) {
      setToast(err.message);
    }
  };

  const handleRenameCategory = async (cat: SourceCategory) => {
    const trimmed = renameCatValue.trim();
    if (!trimmed || trimmed === cat.name) {
      setRenamingCatId(null);
      return;
    }
    try {
      await api.renameCategory(cat.id, trimmed);
      setRenamingCatId(null);
      setExpandedCats((prev) => {
        const next = new Set(prev);
        if (next.has(cat.name)) {
          next.delete(cat.name);
          next.add(trimmed);
        }
        return next;
      });
      onRefresh();
    } catch (err: any) {
      setToast(err.message);
    }
  };

  const handleDeleteCategory = async (cat: SourceCategory, count: number) => {
    if (count > 0) {
      const delSources = window.confirm(
        `删除分类「${cat.name}」：点击【确定】同时删除该分类下的可删网站源；点击【取消】则中止操作。`,
      );
      if (!delSources) return;
      await api.deleteCategory(cat.id, true);
    } else {
      if (!window.confirm(`确定删除空分类「${cat.name}」吗？`)) return;
      await api.deleteCategory(cat.id, false);
    }
    onRefresh();
  };

  const openAddSourceModal = (defaultCatName: string) => {
    setSourceForm({ category: defaultCatName });
    setExpandedCats((prev) => new Set(prev).add(defaultCatName));
  };

  const handleToggle = async (ch: SourceChannel) => {
    await api.updateSource(ch.id, { enabled: !ch.enabled });
    onRefresh();
  };

  const handleBatchToggle = async (catName: string, enabled: boolean) => {
    await api.batchToggleSchool(catName, enabled);
    onRefresh();
  };

  const handleSyncGroup = async (catName: string) => {
    setSyncingKey(`cat:${catName}`);
    setToast('');
    try {
      const res = await api.syncSchoolGroup(catName);
      const totalCreated = res.results.reduce((acc, r) => acc + (r.created || 0), 0);
      setToast(`「${catName}」已开启站点抓取完成，新增 ${totalCreated} 条`);
      onRefresh();
    } catch (err: any) {
      setToast(`抓取失败：${err.message}`);
    } finally {
      setSyncingKey(null);
    }
  };

  const handleSyncSingle = async (ch: SourceChannel) => {
    setSyncingKey(ch.id);
    setToast('');
    try {
      const res = await api.syncSource(ch.id);
      const r = res.result;
      setToast(
        r.ok
          ? `「${ch.name}」同步完成，新增 ${r.created ?? r.handled ?? 0} 条`
          : `「${ch.name}」异常：${r.error || '失败'}`,
      );
      onRefresh();
    } catch (err: any) {
      setToast(`「${ch.name}」异常：${err.message}`);
    } finally {
      setSyncingKey(null);
    }
  };

  const handleDeleteSource = async (ch: SourceChannel) => {
    if (!window.confirm(`确定删除来源「${ch.name}」吗？`)) return;
    try {
      await api.deleteSource(ch.id);
      onRefresh();
    } catch (err: any) {
      setToast(err.message);
    }
  };

  return (
    <div className="max-w-5xl mx-auto p-4 sm:py-6 space-y-4">
      {/* Top Controls: Collapse/Expand All + Add Category */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="text-xs text-slate-500">
          此处的开关仅控制后台<strong className="text-slate-700">是否采集</strong>
          ；点击分类标题可展开或收起。
          {groupBufferPending > 0 && `（群缓冲池：${groupBufferPending} 条）`}
        </div>

        <div className="flex items-center gap-2 text-xs">
          <button
            type="button"
            onClick={expandedCats.size === categories.length ? collapseAll : expandAll}
            className="px-2.5 py-1.5 rounded-lg border border-slate-200 bg-white text-slate-600 hover:bg-slate-50 cursor-pointer"
          >
            {expandedCats.size === categories.length ? '全部折叠' : '全部展开'}
          </button>

          <button
            type="button"
            onClick={() => setAddingCat(true)}
            className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-slate-900 text-white font-medium hover:bg-slate-800 cursor-pointer"
          >
            <FolderPlus className="w-3.5 h-3.5" />
            新建分类
          </button>
        </div>
      </div>

      {toast && (
        <div className="rounded-xl bg-slate-900 text-white px-4 py-2.5 text-xs flex justify-between items-center">
          <span>{toast}</span>
          <button
            type="button"
            aria-label="关闭提示"
            onClick={() => setToast('')}
            className="text-slate-400 hover:text-white cursor-pointer"
          >
            ✕
          </button>
        </div>
      )}

      {/* Inline New Category Form */}
      {addingCat && (
        <form
          onSubmit={handleCreateCategory}
          className="bg-white rounded-xl border border-slate-200 p-3.5 flex items-center gap-2 text-xs"
        >
          <input
            type="text"
            autoFocus
            required
            value={newCatName}
            aria-label="新分类名称"
            onChange={(e) => setNewCatName(e.target.value)}
            placeholder="输入新来源分类名称（如：学科竞赛网 / 浙江大学）"
            className="flex-1 rounded-lg border border-slate-300 px-3 py-1.5"
          />
          <button
            type="submit"
            className="px-3 py-1.5 rounded-lg bg-slate-900 text-white font-medium cursor-pointer"
          >
            创建
          </button>
          <button
            type="button"
            onClick={() => setAddingCat(false)}
            className="px-3 py-1.5 rounded-lg border border-slate-200 text-slate-600 cursor-pointer"
          >
            取消
          </button>
        </form>
      )}

      {/* Collapsible Category Accordions */}
      <div className="space-y-2.5">
        {categories.map((cat) => {
          const list = groupedByCat.get(cat.name) || [];
          const enabledCount = list.filter((s) => s.enabled).length;
          const isExpanded = expandedCats.has(cat.name);
          const isSyncing = syncingKey === `cat:${cat.name}`;
          const hasWebOrRss = list.some((s) => s.source_type === 'web' || s.source_type === 'rss');

          return (
            <section
              key={cat.id}
              className="bg-white rounded-xl border border-slate-200 overflow-hidden"
            >
              {/* Collapsible Header */}
              <div className="relative px-4 py-3 flex flex-wrap items-center justify-between gap-3 hover:bg-slate-50/80 select-none">
                <div className="flex items-center gap-2 min-w-0">
                  {isExpanded ? (
                    <ChevronDown className="w-4 h-4 text-slate-500 shrink-0" />
                  ) : (
                    <ChevronRight className="w-4 h-4 text-slate-500 shrink-0" />
                  )}

                  {renamingCatId === cat.id ? (
                    <div className="flex items-center gap-1.5" onClick={(e) => e.stopPropagation()}>
                      <input
                        type="text"
                        autoFocus
                        value={renameCatValue}
                        aria-label="分类名称"
                        onChange={(e) => setRenameCatValue(e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === 'Enter') handleRenameCategory(cat);
                          if (e.key === 'Escape') setRenamingCatId(null);
                        }}
                        className="rounded border border-slate-300 px-2 py-0.5 text-xs font-medium"
                      />
                      <button
                        type="button"
                        onClick={() => handleRenameCategory(cat)}
                        className="px-2 py-0.5 rounded bg-slate-900 text-white text-xs cursor-pointer"
                      >
                        保存
                      </button>
                    </div>
                  ) : (
                    <h3>
                      <button
                        type="button"
                        aria-expanded={isExpanded}
                        onClick={() => toggleExpand(cat.name)}
                        className="text-sm font-semibold text-slate-900 after:absolute after:inset-0 after:cursor-pointer"
                      >
                        {cat.name}
                      </button>
                    </h3>
                  )}

                  <span className="text-xs text-slate-400">
                    采集开启 {enabledCount} / {list.length}
                  </span>
                </div>

                {/* Category Actions */}
                <div className="relative flex flex-wrap items-center gap-1.5 text-xs">
                  <button
                    type="button"
                    onClick={() => openAddSourceModal(cat.name)}
                    className="inline-flex items-center gap-1 px-2 py-1 rounded border border-slate-200 text-slate-600 hover:bg-slate-100 cursor-pointer"
                  >
                    <Plus className="w-3 h-3" />
                    添加源
                  </button>

                  {list.length > 0 && (
                    <>
                      <button
                        type="button"
                        onClick={() => handleBatchToggle(cat.name, true)}
                        className="px-2 py-1 rounded border border-slate-200 text-slate-600 hover:bg-slate-100 cursor-pointer"
                      >
                        全开
                      </button>
                      <button
                        type="button"
                        onClick={() => handleBatchToggle(cat.name, false)}
                        className="px-2 py-1 rounded border border-slate-200 text-slate-600 hover:bg-slate-100 cursor-pointer"
                      >
                        全关
                      </button>
                    </>
                  )}

                  {hasWebOrRss && (
                    <button
                      type="button"
                      disabled={isSyncing || enabledCount === 0}
                      onClick={() => handleSyncGroup(cat.name)}
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-slate-900 text-white hover:bg-slate-800 cursor-pointer disabled:opacity-35"
                    >
                      <RefreshCw className={`w-3 h-3 ${isSyncing ? 'animate-spin' : ''}`} />
                      抓取
                    </button>
                  )}

                  <button
                    type="button"
                    title="重命名分类"
                    onClick={() => {
                      setRenamingCatId(cat.id);
                      setRenameCatValue(cat.name);
                    }}
                    className="p-1.5 rounded text-slate-400 hover:text-slate-700 hover:bg-slate-100 cursor-pointer"
                  >
                    <Edit2 className="w-3.5 h-3.5" />
                  </button>

                  <button
                    type="button"
                    title="删除分类"
                    onClick={() => handleDeleteCategory(cat, list.length)}
                    className="p-1.5 rounded text-slate-400 hover:text-rose-600 hover:bg-rose-50 cursor-pointer"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>

              {/* Expanded Sources Grid */}
              {isExpanded && (
                <div className="border-t border-slate-200">
                  {list.length === 0 ? (
                    <div className="py-6 text-center text-xs text-slate-400">
                      该分类下暂无信息源，可点击右上角「添加源」新增。
                    </div>
                  ) : (
                    <div className="grid grid-cols-1 sm:grid-cols-2 divide-y sm:divide-y-0 sm:gap-px bg-slate-100">
                      {list.map((ch) => (
                        <div
                          key={ch.id}
                          className="bg-white px-4 py-3 flex items-center justify-between gap-3"
                        >
                          <div className="min-w-0 flex-1">
                            <div className="flex items-center gap-2">
                              <span
                                className={`w-1.5 h-1.5 rounded-full shrink-0 ${
                                  !ch.enabled
                                    ? 'bg-slate-300'
                                    : ch.status === 'error' || ch.status === 'auth_expired'
                                      ? 'bg-rose-500'
                                      : ch.status === 'ok'
                                        ? 'bg-emerald-500'
                                        : 'bg-slate-300'
                                }`}
                              />
                              <span
                                className={`text-sm truncate ${
                                  ch.enabled ? 'font-medium text-slate-900' : 'text-slate-400'
                                }`}
                              >
                                {ch.name}
                              </span>
                              <span className="text-[11px] text-slate-400 shrink-0">
                                {ch.config?.category_group ||
                                  SOURCE_TYPE_LABELS[ch.source_type] ||
                                  ch.source_type}
                              </span>
                            </div>

                            <div className="mt-0.5 flex items-center gap-2 text-[11px] text-slate-400">
                              {ch.config?.url && (
                                <a
                                  href={ch.config.url}
                                  target="_blank"
                                  rel="noreferrer"
                                  className="inline-flex items-center gap-0.5 hover:text-blue-600"
                                >
                                  原网址
                                  <ExternalLink className="w-2.5 h-2.5" />
                                </a>
                              )}
                              {ch.config?.description && (
                                <span className="truncate">{ch.config.description}</span>
                              )}
                              {ch.last_success_at && (
                                <span>同步 {formatDateOnly(ch.last_success_at)}</span>
                              )}
                              {ch.status === 'error' && ch.enabled && (
                                <span className="text-rose-500" title={ch.last_error || ''}>
                                  失败
                                </span>
                              )}
                            </div>
                          </div>

                          <div className="flex items-center gap-1.5 shrink-0">
                            {ch.enabled &&
                              (ch.source_type === 'web' ||
                                ch.source_type === 'rss' ||
                                ch.source_type === 'wechat_group' ||
                                ch.source_type === 'dingtalk') && (
                                <button
                                  type="button"
                                  title="立即同步"
                                  disabled={syncingKey === ch.id}
                                  onClick={() => handleSyncSingle(ch)}
                                  className="p-1 rounded text-slate-400 hover:text-slate-700 hover:bg-slate-100 cursor-pointer"
                                >
                                  <RefreshCw
                                    className={`w-3.5 h-3.5 ${
                                      syncingKey === ch.id ? 'animate-spin' : ''
                                    }`}
                                  />
                                </button>
                              )}

                            <button
                              type="button"
                              title="编辑来源"
                              onClick={() =>
                                setSourceForm({ category: ch.school_tag, editingSource: ch })
                              }
                              className="p-1 rounded text-slate-400 hover:text-slate-700 hover:bg-slate-100 cursor-pointer"
                            >
                              <Edit2 className="w-3.5 h-3.5" />
                            </button>

                            {(ch.source_type === 'web' || ch.source_type === 'rss') && (
                              <button
                                type="button"
                                title="删除来源"
                                onClick={() => handleDeleteSource(ch)}
                                className="p-1 rounded text-slate-400 hover:text-rose-600 hover:bg-rose-50 cursor-pointer"
                              >
                                <Trash2 className="w-3.5 h-3.5" />
                              </button>
                            )}

                            {/* Collection Switch */}
                            <Switch.Root
                              aria-label={`${ch.name}采集`}
                              title={ch.enabled ? '关闭采集' : '开启采集'}
                              checked={ch.enabled}
                              onCheckedChange={() => handleToggle(ch)}
                              className={`ml-1 relative inline-flex h-5 w-9 shrink-0 rounded-full transition-colors cursor-pointer ${
                                ch.enabled ? 'bg-slate-900' : 'bg-slate-200'
                              }`}
                            >
                              <Switch.Thumb
                                className={`inline-block h-4 w-4 transform rounded-full bg-white transition-transform mt-0.5 ${
                                  ch.enabled ? 'translate-x-4.5' : 'translate-x-0.5'
                                }`}
                              />
                            </Switch.Root>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </section>
          );
        })}
      </div>

      {sourceForm && (
        <SourceFormDialog
          {...sourceForm}
          categories={categories}
          onClose={() => setSourceForm(null)}
          onRefresh={onRefresh}
        />
      )}
    </div>
  );
};
