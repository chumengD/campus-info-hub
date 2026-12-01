import { useState, type FormEvent } from 'react';
import { X } from 'lucide-react';
import { api } from '../api';
import type { SourceCategory, SourceChannel } from '../types';
import { Modal, ModalTitle } from './ui/Modal';

interface Props {
  category: string;
  editingSource?: SourceChannel;
  categories: SourceCategory[];
  onClose: () => void;
  onRefresh: () => void;
}

export function SourceFormDialog({
  category,
  editingSource,
  categories,
  onClose,
  onRefresh,
}: Props) {
  const [error, setError] = useState('');
  const [formType, setFormType] = useState<'web' | 'rss'>(
    editingSource?.source_type === 'rss' ? 'rss' : 'web',
  );
  const [formCategory, setFormCategory] = useState(category);
  const [formName, setFormName] = useState(editingSource?.name || '');
  const [formUrl, setFormUrl] = useState<string>(editingSource?.config.url || '');
  const [formInterval, setFormInterval] = useState(
    Number(editingSource?.config.interval_minutes) || 120,
  );
  const [savingSource, setSavingSource] = useState(false);

  const handleSaveSourceForm = async (e: FormEvent) => {
    e.preventDefault();
    if (!formName.trim()) return;
    setSavingSource(true);
    try {
      if (editingSource) {
        const nextCfg = { ...editingSource.config };
        if (editingSource.source_type === 'web' || editingSource.source_type === 'rss') {
          nextCfg.url = formUrl.trim();
          nextCfg.interval_minutes = Math.max(5, Number(formInterval) || 60);
        }
        await api.updateSource(editingSource.id, {
          name: formName.trim(),
          school_tag: formCategory,
          config: nextCfg,
        });
      } else {
        await api.createSource({
          source_type: formType,
          name: formName.trim(),
          school_tag: formCategory,
          enabled: true,
          config: {
            url: formUrl.trim(),
            interval_minutes: Math.max(5, Number(formInterval) || 120),
            is_wechat_mp: formType === 'rss',
          },
        });
      }
      onClose();
      onRefresh();
    } catch (err: any) {
      setError(err.message);
    } finally {
      setSavingSource(false);
    }
  };

  return (
    <Modal open onClose={onClose} className="max-w-md">
      {error && (
        <p role="alert" className="px-5 pt-3 text-sm text-rose-600">
          {error}
        </p>
      )}
      <div className="px-5 py-3.5 border-b border-slate-200 flex items-center justify-between">
        <ModalTitle className="text-sm font-bold text-slate-900">
          {editingSource ? '编辑信息源' : '添加信息源'}
        </ModalTitle>
        <button
          type="button"
          onClick={onClose}
          aria-label="关闭信息源窗口"
          className="p-1 rounded text-slate-400 hover:bg-slate-100 cursor-pointer"
        >
          <X className="w-4 h-4" />
        </button>
      </div>

      <form onSubmit={handleSaveSourceForm} className="p-5 space-y-3.5 text-xs">
        <div className="grid grid-cols-2 gap-3">
          <div>
            <label htmlFor="source-formCategory" className="block text-slate-500 mb-1">
              所属分类
            </label>
            <select
              id="source-formCategory"
              value={formCategory}
              onChange={(e) => setFormCategory(e.target.value)}
              className="w-full rounded-lg border border-slate-300 px-3 py-2"
            >
              {categories.map((c) => (
                <option key={c.id} value={c.name}>
                  {c.name}
                </option>
              ))}
            </select>
          </div>

          {!editingSource && (
            <div>
              <label htmlFor="source-formType" className="block text-slate-500 mb-1">
                类型
              </label>
              <select
                id="source-formType"
                value={formType}
                onChange={(e) => setFormType(e.target.value as 'web' | 'rss')}
                className="w-full rounded-lg border border-slate-300 px-3 py-2"
              >
                <option value="web">公开网站栏目</option>
                <option value="rss">RSS 订阅</option>
              </select>
            </div>
          )}
        </div>

        <div>
          <label htmlFor="source-formName" className="block text-slate-500 mb-1">
            来源名称
          </label>
          <input
            id="source-formName"
            type="text"
            required
            value={formName}
            onChange={(e) => setFormName(e.target.value)}
            placeholder="如：电子信息学院"
            className="w-full rounded-lg border border-slate-300 px-3 py-2"
          />
        </div>

        {(!editingSource ||
          editingSource.source_type === 'web' ||
          editingSource.source_type === 'rss') && (
          <>
            <div>
              <label htmlFor="source-formUrl" className="block text-slate-500 mb-1">
                列表网址 / RSS 链接
              </label>
              <input
                id="source-formUrl"
                type="url"
                required
                value={formUrl}
                onChange={(e) => setFormUrl(e.target.value)}
                placeholder="https://..."
                className="w-full rounded-lg border border-slate-300 px-3 py-2"
              />
            </div>
            <div>
              <label htmlFor="source-formInterval" className="block text-slate-500 mb-1">
                自动轮询间隔（分钟）
              </label>
              <input
                id="source-formInterval"
                type="number"
                min={5}
                value={formInterval}
                onChange={(e) => setFormInterval(Number(e.target.value))}
                className="w-full rounded-lg border border-slate-300 px-3 py-2"
              />
            </div>
          </>
        )}

        <div className="flex justify-end gap-2 pt-2">
          <button
            type="button"
            onClick={onClose}
            className="px-3.5 py-1.5 rounded-lg border border-slate-300 text-slate-600 cursor-pointer"
          >
            取消
          </button>
          <button
            type="submit"
            disabled={savingSource}
            className="px-4 py-1.5 rounded-lg bg-slate-900 text-white font-medium cursor-pointer disabled:opacity-50"
          >
            保存
          </button>
        </div>
      </form>
    </Modal>
  );
}
