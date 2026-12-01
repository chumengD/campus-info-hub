import { useEffect, useState, type ReactElement } from 'react';
import * as Menu from '@radix-ui/react-context-menu';
import {
  ArrowLeftRight,
  Bookmark,
  CheckCircle2,
  CircleDot,
  ExternalLink,
  Eye,
  Trash2,
} from 'lucide-react';
import type { NoticeCard } from '../types';

interface Props {
  card: NoticeCard;
  children: ReactElement;
  onPatch: (card: NoticeCard, patch: Partial<NoticeCard>) => void;
  onDelete: (card: NoticeCard) => void;
}

const itemClass =
  'flex cursor-pointer select-none items-center gap-2 px-3 py-2 outline-none data-[highlighted]:bg-slate-100';

export function NoticeContextMenu({ card, children, onPatch, onDelete }: Props) {
  const [open, setOpen] = useState(false);
  useEffect(() => {
    if (!open) return;
    const dismiss = () => setOpen(false);
    window.addEventListener('scroll', dismiss, true);
    return () => window.removeEventListener('scroll', dismiss, true);
  }, [open]);

  return (
    <Menu.Root modal={false} open={open} onOpenChange={setOpen}>
      <Menu.Trigger asChild>{children}</Menu.Trigger>
      <Menu.Portal>
        <Menu.Content
          aria-label="通知操作"
          collisionPadding={8}
          className="z-50 w-48 rounded-xl border border-slate-200 bg-white py-1.5 text-xs text-slate-700 shadow-xl"
        >
          {card.status !== 'unread' && (
            <Menu.Item onSelect={() => onPatch(card, { status: 'unread' })} className={itemClass}>
              <CircleDot className="w-3.5 h-3.5 text-blue-600" />
              <span>标为未读</span>
            </Menu.Item>
          )}

          {card.status !== 'read' && (
            <Menu.Item onSelect={() => onPatch(card, { status: 'read' })} className={itemClass}>
              <Eye className="w-3.5 h-3.5 text-slate-500" />
              <span>标为已读</span>
            </Menu.Item>
          )}

          <Menu.Item
            onSelect={() => onPatch(card, { status: card.status === 'done' ? 'read' : 'done' })}
            className={itemClass}
          >
            <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" />
            <span>{card.status === 'done' ? '取消已处理' : '标为已处理'}</span>
          </Menu.Item>

          <Menu.Item
            onSelect={() => onPatch(card, { status: card.status === 'saved' ? 'read' : 'saved' })}
            className={itemClass}
          >
            <Bookmark
              className="w-3.5 h-3.5 text-blue-600"
              fill={card.status === 'saved' ? 'currentColor' : 'none'}
            />
            <span>{card.status === 'saved' ? '取消永久保存' : '保存通知（不过期）'}</span>
          </Menu.Item>

          <Menu.Separator className="my-1 border-t border-slate-100" />

          <Menu.Item
            onSelect={() =>
              onPatch(card, {
                notice_type: card.notice_type === 'announcement' ? 'actionable' : 'announcement',
              })
            }
            className={itemClass}
          >
            <ArrowLeftRight className="w-3.5 h-3.5 text-slate-400" />
            <span>
              {card.notice_type === 'announcement' ? '移至「需处理」' : '移至「公示声明」'}
            </span>
          </Menu.Item>

          {card.source_url && (
            <Menu.Item asChild className={itemClass}>
              <a href={card.source_url} target="_blank" rel="noreferrer">
                <ExternalLink className="w-3.5 h-3.5 text-slate-400" />
                <span>打开原网页</span>
              </a>
            </Menu.Item>
          )}

          <Menu.Separator className="my-1 border-t border-slate-100" />

          <Menu.Item
            onSelect={() => onDelete(card)}
            className={`${itemClass} text-rose-600 data-[highlighted]:bg-rose-50`}
          >
            <Trash2 className="w-3.5 h-3.5" />
            <span>删除通知</span>
          </Menu.Item>
        </Menu.Content>
      </Menu.Portal>
    </Menu.Root>
  );
}
