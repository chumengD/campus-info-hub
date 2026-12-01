import React, { useEffect, useMemo, useState } from 'react';
import { ChevronDown, ChevronRight, Search } from 'lucide-react';
import { api } from '../api';
import { CardDetailDrawer } from '../components/CardDetailDrawer';
import { NoticeCardItem } from '../components/NoticeCardItem';
import { makeSourceKey, SourceViewFilterPopover } from '../components/SourceViewFilterPopover';
import type { CardStats, CardStatus, NoticeCard, SourceCategory, SourceChannel } from '../types';
import { getDeadlineBadgeInfo, SOURCE_TYPE_LABELS } from '../utils/time';

type BoardView = 'actionable' | 'ddl' | 'announcement' | 'all';

const HIDDEN_SOURCES_STORAGE_KEY = 'campus_hub_hidden_sources_v1';

const STATUS_TABS: Array<{ value: '' | CardStatus; label: string }> = [
  { value: '', label: '全部状态' },
  { value: 'unread', label: '未读' },
  { value: 'read', label: '已读' },
  { value: 'done', label: '已处理' },
  { value: 'saved', label: '已保存' },
];

interface Props {
  active: boolean;
  categories: SourceCategory[];
  sources: SourceChannel[];
  stats: CardStats | null;
  revision: number;
  onRefresh: () => void;
  onRead: () => void;
}

export function DashboardPage({
  active,
  categories,
  sources,
  stats,
  revision,
  onRefresh,
  onRead,
}: Props) {
  const [boardView, setBoardView] = useState<BoardView>('actionable');

  const [cards, setCards] = useState<NoticeCard[]>([]);
  const [loadingCards, setLoadingCards] = useState(false);
  const [statusFilter, setStatusFilter] = useState<'' | CardStatus>('');
  const [searchQuery, setSearchQuery] = useState('');

  // View-only source filter (independent of collection enabled switches)
  const [hiddenSourceKeys, setHiddenSourceKeys] = useState<Set<string>>(() => {
    try {
      const raw = localStorage.getItem(HIDDEN_SOURCES_STORAGE_KEY);
      return raw ? new Set(JSON.parse(raw)) : new Set();
    } catch {
      return new Set();
    }
  });

  // Collapsed source groups on the Notice board
  const [collapsedGroups, setCollapsedGroups] = useState<Set<string>>(new Set());

  const [selectedCardId, setSelectedCardId] = useState<number | null>(null);
  const handleUpdateHiddenSources = (next: Set<string>) => {
    setHiddenSourceKeys(next);
    try {
      localStorage.setItem(HIDDEN_SOURCES_STORAGE_KEY, JSON.stringify(Array.from(next)));
    } catch {
      // ignore
    }
  };

  useEffect(() => {
    if (!active) return;
    let current = true;
    setLoadingCards(true);
    api
      .listCards({ view: boardView, status: statusFilter, q: searchQuery, limit: 300 })
      .then(({ items }) => {
        if (current) setCards(items);
      })
      .catch(console.error)
      .finally(() => {
        if (current) setLoadingCards(false);
      });
    return () => {
      current = false;
    };
  }, [active, boardView, statusFilter, searchQuery, revision]);

  const handleQuickPatch = async (card: NoticeCard, patch: Record<string, any>) => {
    await api.patchCard(card.id, patch);
    onRefresh();
  };

  const handleDelete = async (card: NoticeCard) => {
    await api.deleteCard(card.id);
    onRefresh();
  };

  const handleSelectCard = (c: NoticeCard) => {
    if (c.status === 'unread') {
      setCards((prev) =>
        prev.map((item) => (item.id === c.id ? { ...item, status: 'read' } : item)),
      );
      api.patchCard(c.id, { status: 'read' }).then(onRead);
    }
    setSelectedCardId(c.id);
  };

  const extraSourcePairs = useMemo(() => {
    return cards.map((c) => ({
      schoolTag: c.school_tag || '通用',
      name: c.channel_name || SOURCE_TYPE_LABELS[c.source_type] || c.source_type,
    }));
  }, [cards]);

  // Apply view-visibility source filter
  const visibleCards = useMemo(() => {
    if (hiddenSourceKeys.size === 0) return cards;
    return cards.filter((c) => {
      const sName = c.channel_name || SOURCE_TYPE_LABELS[c.source_type] || c.source_type;
      const key = makeSourceKey(c.school_tag || '通用', sName);
      return !hiddenSourceKeys.has(key);
    });
  }, [cards, hiddenSourceKeys]);

  // Group visible cards by same Source into collapsible sections (ordered by Category sort_order)
  const sourceGroups = useMemo(() => {
    const catOrder = new Map<string, number>();
    categories.forEach((c, idx) => catOrder.set(c.name, idx));

    const map = new Map<
      string,
      {
        key: string;
        schoolTag: string;
        sourceName: string;
        items: NoticeCard[];
        unreadCount: number;
      }
    >();

    visibleCards.forEach((c) => {
      const school = c.school_tag || '通用';
      const sName = c.channel_name || SOURCE_TYPE_LABELS[c.source_type] || c.source_type;
      const key = makeSourceKey(school, sName);
      if (!map.has(key)) {
        map.set(key, {
          key,
          schoolTag: school,
          sourceName: sName,
          items: [],
          unreadCount: 0,
        });
      }
      const grp = map.get(key)!;
      grp.items.push(c);
      if (c.status === 'unread') grp.unreadCount += 1;
    });

    return Array.from(map.values()).sort((a, b) => {
      const oa = catOrder.get(a.schoolTag) ?? 999;
      const ob = catOrder.get(b.schoolTag) ?? 999;
      if (oa !== ob) return oa - ob;
      return a.sourceName.localeCompare(b.sourceName, 'zh-CN');
    });
  }, [visibleCards, categories]);

  const toggleGroupCollapse = (key: string) => {
    const next = new Set(collapsedGroups);
    if (next.has(key)) next.delete(key);
    else next.add(key);
    setCollapsedGroups(next);
  };

  const allGroupKeys = sourceGroups.map((g) => g.key);
  const areAllCollapsed =
    allGroupKeys.length > 0 && allGroupKeys.every((k) => collapsedGroups.has(k));

  const ddlSections = useMemo(() => {
    if (boardView !== 'ddl') return null;
    const active = visibleCards.filter((c) => c.status !== 'done');
    const done = visibleCards.filter((c) => c.status === 'done');

    const urgent: NoticeCard[] = [];
    const week: NoticeCard[] = [];
    const later: NoticeCard[] = [];

    active.forEach((c) => {
      const info = getDeadlineBadgeInfo(c.primary_deadline, c.has_uncertain_time);
      if (info.tone === 'overdue' || info.tone === 'urgent') {
        urgent.push(c);
      } else if (info.tone === 'soon') {
        week.push(c);
      } else {
        later.push(c);
      }
    });

    return [
      { title: '48 小时内截止', items: urgent },
      { title: '7 天内截止', items: week },
      { title: '后续与时间待定', items: later },
      ...(done.length > 0 ? [{ title: '已处理', items: done }] : []),
    ];
  }, [boardView, visibleCards]);

  if (!active) return null;

  return (
    <>
      <div className="max-w-5xl mx-auto p-4 sm:py-6 space-y-3.5">
        {/* Row 1: View Switcher + Search + Source View Filter */}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="inline-flex rounded-lg bg-slate-200/70 p-0.5 text-xs">
            <button
              type="button"
              aria-pressed={boardView === 'actionable'}
              onClick={() => setBoardView('actionable')}
              className={`px-3 py-1.5 rounded-md font-medium cursor-pointer transition ${
                boardView === 'actionable'
                  ? 'bg-white text-slate-900 shadow-2xs'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              需处理 {stats ? `(${stats.actionable_count})` : ''}
            </button>
            <button
              type="button"
              aria-pressed={boardView === 'ddl'}
              onClick={() => setBoardView('ddl')}
              className={`px-3 py-1.5 rounded-md font-medium cursor-pointer transition ${
                boardView === 'ddl'
                  ? 'bg-white text-slate-900 shadow-2xs'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              截止倒计时{' '}
              {stats && stats.urgent_48h_count > 0 ? `· ${stats.urgent_48h_count}紧急` : ''}
            </button>
            <button
              type="button"
              aria-pressed={boardView === 'announcement'}
              onClick={() => setBoardView('announcement')}
              className={`px-3 py-1.5 rounded-md font-medium cursor-pointer transition ${
                boardView === 'announcement'
                  ? 'bg-white text-slate-900 shadow-2xs'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              公示声明 {stats ? `(${stats.announcement_count})` : ''}
            </button>
            <button
              type="button"
              aria-pressed={boardView === 'all'}
              onClick={() => setBoardView('all')}
              className={`px-3 py-1.5 rounded-md font-medium cursor-pointer transition ${
                boardView === 'all'
                  ? 'bg-white text-slate-900 shadow-2xs'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              全部
            </button>
          </div>

          <div className="flex flex-wrap items-center gap-2 text-xs">
            <div className="relative">
              <Search className="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                aria-label="搜索通知"
                placeholder="搜索通知..."
                className="w-40 sm:w-48 pl-8 pr-2.5 py-1.5 rounded-lg border border-slate-200 bg-white text-xs focus:outline-none focus:border-slate-400"
              />
            </div>

            <SourceViewFilterPopover
              categories={categories}
              channels={sources}
              extraSourcePairs={extraSourcePairs}
              hiddenKeys={hiddenSourceKeys}
              onChangeHiddenKeys={handleUpdateHiddenSources}
            />
          </div>
        </div>

        {/* Row 2: Status Tabs (未读 / 已读 / 已处理 / 已保存) + Collapse All Toggle */}
        <div className="flex items-center justify-between gap-2 text-xs">
          <div className="flex flex-wrap items-center gap-1">
            {STATUS_TABS.map((tab) => {
              const count =
                tab.value === 'unread'
                  ? stats?.unread_count
                  : tab.value === 'read'
                    ? stats?.read_count
                    : tab.value === 'done'
                      ? stats?.done_count
                      : tab.value === 'saved'
                        ? stats?.saved_count
                        : undefined;

              return (
                <button
                  aria-pressed={statusFilter === tab.value}
                  key={tab.value || 'all'}
                  type="button"
                  onClick={() => setStatusFilter(tab.value)}
                  className={`px-2.5 py-1 rounded-md cursor-pointer transition ${
                    statusFilter === tab.value
                      ? 'bg-slate-900 text-white font-medium'
                      : 'text-slate-500 hover:bg-slate-200/60'
                  }`}
                >
                  {tab.label}
                  {count !== undefined ? ` ${count}` : ''}
                </button>
              );
            })}
          </div>

          {boardView !== 'ddl' && sourceGroups.length > 1 && (
            <button
              type="button"
              onClick={() =>
                setCollapsedGroups(areAllCollapsed ? new Set() : new Set(allGroupKeys))
              }
              className="text-slate-400 hover:text-slate-700 cursor-pointer shrink-0"
            >
              {areAllCollapsed ? '展开全部来源' : '折叠全部来源'}
            </button>
          )}
        </div>

        {/* Grouped & Collapsible Notice List */}
        {loadingCards && cards.length === 0 ? (
          <div className="py-16 text-center text-xs text-slate-400">加载中...</div>
        ) : visibleCards.length === 0 ? (
          <div className="bg-white rounded-xl border border-slate-200 py-14 text-center text-xs text-slate-400">
            当前筛选下暂无通知
          </div>
        ) : boardView !== 'ddl' ? (
          <div className="space-y-2.5">
            {sourceGroups.map((grp) => {
              const isCollapsed = collapsedGroups.has(grp.key);
              return (
                <section
                  key={grp.key}
                  className="bg-white rounded-xl border border-slate-200 overflow-hidden"
                >
                  <button
                    type="button"
                    aria-expanded={!isCollapsed}
                    onClick={() => toggleGroupCollapse(grp.key)}
                    className="w-full text-left px-4 py-2.5 bg-slate-50/70 hover:bg-slate-100/70 flex items-center justify-between gap-3 cursor-pointer select-none"
                  >
                    <div className="flex items-center gap-2 min-w-0">
                      {isCollapsed ? (
                        <ChevronRight className="w-4 h-4 text-slate-400 shrink-0" />
                      ) : (
                        <ChevronDown className="w-4 h-4 text-slate-400 shrink-0" />
                      )}
                      <span className="px-1.5 py-0.5 rounded bg-slate-200/70 text-slate-600 text-[11px] font-medium shrink-0">
                        {grp.schoolTag}
                      </span>
                      <span className="text-xs font-semibold text-slate-800 truncate">
                        {grp.sourceName}
                      </span>
                    </div>

                    <div className="flex items-center gap-2.5 text-xs text-slate-400 shrink-0">
                      {grp.unreadCount > 0 && (
                        <span className="inline-flex items-center gap-1 text-blue-600 font-medium">
                          <span className="w-1.5 h-1.5 rounded-full bg-blue-600" />
                          {grp.unreadCount} 未读
                        </span>
                      )}
                      <span>{grp.items.length} 条</span>
                    </div>
                  </button>

                  {!isCollapsed && (
                    <div className="divide-y divide-slate-100 border-t border-slate-100">
                      {grp.items.map((card) => (
                        <NoticeCardItem
                          key={card.id}
                          card={card}
                          hideSourceMeta={true}
                          onSelect={handleSelectCard}

                          onQuickPatch={handleQuickPatch}
                          onDelete={handleDelete}
                        />
                      ))}
                    </div>
                  )}
                </section>
              );
            })}
          </div>
        ) : (
          <div className="space-y-5">
            {ddlSections?.map(
              (sec) =>
                sec.items.length > 0 && (
                  <section
                    key={sec.title}
                    className="bg-white rounded-xl border border-slate-200 overflow-hidden"
                  >
                    <div className="px-4 py-2.5 bg-slate-50/70 border-b border-slate-100 text-xs font-semibold text-slate-700">
                      {sec.title}（{sec.items.length}）
                    </div>
                    <div className="divide-y divide-slate-100">
                      {sec.items.map((card) => (
                        <NoticeCardItem
                          key={card.id}
                          card={card}
                          onSelect={handleSelectCard}

                          onQuickPatch={handleQuickPatch}
                          onDelete={handleDelete}
                        />
                      ))}
                    </div>
                  </section>
                ),
            )}
          </div>
        )}
      </div>
      <CardDetailDrawer
        cardId={selectedCardId}
        onClose={() => setSelectedCardId(null)}
        onUpdated={onRefresh}
      />
    </>
  );
}
