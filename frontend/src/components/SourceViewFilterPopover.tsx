import * as Popover from '@radix-ui/react-popover';
import React, { useState } from 'react';
import { ChevronDown, ChevronRight, Filter } from 'lucide-react';
import type { SourceCategory, SourceChannel } from '../types';

export function makeSourceKey(schoolTag: string, sourceName: string): string {
  return `${schoolTag}::${sourceName}`;
}

interface SourceOptionGroup {
  categoryName: string;
  sources: Array<{ key: string; name: string }>;
}

interface Props {
  categories: SourceCategory[];
  channels: SourceChannel[];
  extraSourcePairs: Array<{ schoolTag: string; name: string }>;
  hiddenKeys: Set<string>;
  onChangeHiddenKeys: (next: Set<string>) => void;
}

export const SourceViewFilterPopover: React.FC<Props> = ({
  categories,
  channels,
  extraSourcePairs,
  hiddenKeys,
  onChangeHiddenKeys,
}) => {
  const [expandedCats, setExpandedCats] = useState<Set<string>>(new Set());
  // Merge configured channels and any ad-hoc sources present in cards
  const groupMap = new Map<string, Map<string, string>>();
  categories.forEach((c) => groupMap.set(c.name, new Map()));

  channels.forEach((ch) => {
    const tag = ch.school_tag || '通用';
    if (!groupMap.has(tag)) groupMap.set(tag, new Map());
    groupMap.get(tag)!.set(makeSourceKey(tag, ch.name), ch.name);
  });

  extraSourcePairs.forEach((p) => {
    const tag = p.schoolTag || '通用';
    if (!groupMap.has(tag)) groupMap.set(tag, new Map());
    groupMap.get(tag)!.set(makeSourceKey(tag, p.name), p.name);
  });

  const groups: SourceOptionGroup[] = [];
  groupMap.forEach((srcMap, catName) => {
    if (srcMap.size > 0) {
      groups.push({
        categoryName: catName,
        sources: Array.from(srcMap.entries()).map(([key, name]) => ({ key, name })),
      });
    }
  });

  const allKeys = groups.flatMap((g) => g.sources.map((s) => s.key));
  const hiddenCount = allKeys.filter((k) => hiddenKeys.has(k)).length;

  const toggleSource = (key: string) => {
    const next = new Set(hiddenKeys);
    if (next.has(key)) {
      next.delete(key);
    } else {
      next.add(key);
    }
    onChangeHiddenKeys(next);
  };

  const toggleCategory = (group: SourceOptionGroup) => {
    const keys = group.sources.map((s) => s.key);
    const allVisible = keys.every((k) => !hiddenKeys.has(k));
    const next = new Set(hiddenKeys);
    if (allVisible) {
      keys.forEach((k) => next.add(k));
    } else {
      keys.forEach((k) => next.delete(k));
    }
    onChangeHiddenKeys(next);
  };

  const toggleExpandCat = (catName: string) => {
    const next = new Set(expandedCats);
    if (next.has(catName)) next.delete(catName);
    else next.add(catName);
    setExpandedCats(next);
  };

  return (
    <Popover.Root>
      <Popover.Trigger asChild>
        <button
          type="button"
          className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border text-xs cursor-pointer transition ${
            hiddenCount > 0
              ? 'bg-slate-900 text-white border-slate-900 font-medium'
              : 'bg-white text-slate-700 border-slate-200 hover:bg-slate-50'
          }`}
        >
          <Filter className="w-3.5 h-3.5" />
          <span>来源筛选{hiddenCount > 0 ? ` (已隐藏 ${hiddenCount})` : ''}</span>
        </button>
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content
          align="end"
          sideOffset={6}
          collisionPadding={8}
          aria-label="选择要查看的通知来源"
          className="w-72 max-w-[calc(100vw-1rem)] rounded-xl bg-white border border-slate-200 shadow-xl z-40 overflow-hidden"
        >
          <div className="px-3.5 py-2.5 border-b border-slate-100 flex items-center justify-between text-xs">
            <span className="font-semibold text-slate-800">选择要查看的通知来源</span>
            <div className="flex items-center gap-2 text-[11px]">
              <button
                type="button"
                onClick={() => onChangeHiddenKeys(new Set())}
                className="text-blue-600 hover:underline cursor-pointer"
              >
                全选
              </button>
              <button
                type="button"
                onClick={() => onChangeHiddenKeys(new Set(allKeys))}
                className="text-slate-400 hover:text-slate-700 cursor-pointer"
              >
                全不看
              </button>
            </div>
          </div>

          <div className="max-h-80 overflow-y-auto divide-y divide-slate-100 text-xs">
            {groups.map((grp) => {
              const visibleCount = grp.sources.filter((s) => !hiddenKeys.has(s.key)).length;
              const isExpanded = expandedCats.has(grp.categoryName);
              const allChecked = visibleCount === grp.sources.length;
              const someChecked = visibleCount > 0 && !allChecked;

              return (
                <div key={grp.categoryName} className="py-1">
                  <div className="px-3 py-1.5 flex items-center justify-between hover:bg-slate-50">
                    <div className="flex items-center gap-2 min-w-0">
                      <input
                        type="checkbox"
                        aria-label={`显示${grp.categoryName}的全部来源`}
                        checked={allChecked}
                        ref={(el) => {
                          if (el) el.indeterminate = someChecked;
                        }}
                        onChange={() => toggleCategory(grp)}
                        className="rounded border-slate-300 cursor-pointer"
                      />
                      <button
                        type="button"
                        aria-expanded={isExpanded}
                        onClick={() => toggleExpandCat(grp.categoryName)}
                        className="flex items-center gap-1 font-medium text-slate-800 cursor-pointer"
                      >
                        {isExpanded ? (
                          <ChevronDown className="w-3.5 h-3.5 text-slate-400" />
                        ) : (
                          <ChevronRight className="w-3.5 h-3.5 text-slate-400" />
                        )}
                        <span>{grp.categoryName}</span>
                      </button>
                    </div>
                    <span className="text-[11px] text-slate-400">
                      {visibleCount}/{grp.sources.length}
                    </span>
                  </div>

                  {isExpanded && (
                    <div className="pl-8 pr-3 pb-1.5 space-y-1">
                      {grp.sources.map((src) => (
                        <label
                          key={src.key}
                          className="flex items-center gap-2 py-1 text-slate-600 hover:text-slate-900 cursor-pointer"
                        >
                          <input
                            type="checkbox"
                            checked={!hiddenKeys.has(src.key)}
                            onChange={() => toggleSource(src.key)}
                            className="rounded border-slate-300 cursor-pointer"
                          />
                          <span className="truncate">{src.name}</span>
                        </label>
                      ))}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
};
