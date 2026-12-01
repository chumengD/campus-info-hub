import { Plus, RefreshCw } from 'lucide-react';

const pages = [
  ['dashboard', '通知'],
  ['sources', '渠道'],
  ['settings', '设置'],
  ['help', '帮助'],
] as const;
export type NavTab = (typeof pages)[number][0];

interface Props {
  active: NavTab;
  onNavigate: (page: NavTab) => void;
  hasChannelIssue: boolean;
  syncing: boolean;
  onSync: () => void;
  onManual: () => void;
}

export function AppHeader({
  active,
  onNavigate,
  hasChannelIssue,
  syncing,
  onSync,
  onManual,
}: Props) {
  return (
    <header className="bg-white border-b border-slate-200 px-4 py-2 min-h-14 flex items-center">
      <div className="max-w-5xl w-full mx-auto flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
          <span className="text-sm font-bold text-slate-900 tracking-tight">校园信息聚合</span>

          <nav aria-label="主导航" className="flex items-center gap-1 text-xs">
            {pages.map(([page, label]) => (
              <button
                key={page}
                type="button"
                onClick={() => onNavigate(page)}
                aria-current={active === page ? 'page' : undefined}
                className="inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 font-medium text-slate-600 hover:bg-slate-100 aria-[current=page]:bg-slate-900 aria-[current=page]:text-white"
              >
                {label}
                {page === 'sources' && hasChannelIssue && (
                  <span aria-label="渠道异常" className="size-1.5 rounded-full bg-amber-500" />
                )}
              </button>
            ))}
          </nav>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            disabled={syncing}
            onClick={onSync}
            title="检查已启用的采集渠道，并处理已收到的群消息"
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-200 bg-white hover:bg-slate-50 text-slate-700 text-xs font-medium cursor-pointer disabled:opacity-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${syncing ? 'animate-spin' : ''}`} />
            {syncing ? '同步中' : '同步渠道'}
          </button>

          <button
            type="button"
            onClick={onManual}
            title="粘贴通知正文或链接，添加一条通知"
            className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 text-white text-xs font-medium cursor-pointer"
          >
            <Plus className="w-3.5 h-3.5" />
            手动录入
          </button>
        </div>
      </div>
    </header>
  );
}
