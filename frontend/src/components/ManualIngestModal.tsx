import { Modal, ModalTitle } from './ui/Modal';
import React, { useEffect, useRef, useState } from 'react';
import { ImagePlus, PlusCircle, X } from 'lucide-react';
import { api } from '../api';
import type { SourceCategory } from '../types';

interface Props {
  open: boolean;
  categories: SourceCategory[];
  onClose: () => void;
  onCreated: () => void;
}

export const ManualIngestModal: React.FC<Props> = ({ open, categories, onClose, onCreated }) => {
  const [url, setUrl] = useState('');
  const [title, setTitle] = useState('');
  const [content, setContent] = useState('');
  const [schoolTag, setSchoolTag] = useState('杭电');
  const [sourceName, setSourceName] = useState('手动录入');
  const [submitting, setSubmitting] = useState(false);
  const [ocrLoading, setOcrLoading] = useState(false);
  const [ocrHint, setOcrHint] = useState('');
  const [error, setError] = useState('');
  const fileInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (categories.length > 0 && !categories.some((c) => c.name === schoolTag)) {
      setSchoolTag(categories[0].name);
    }
  }, [categories, schoolTag]);

  const processScreenshotFile = (file: File) => {
    setError('');
    setOcrHint('');
    setOcrLoading(true);
    const reader = new FileReader();
    reader.onload = async () => {
      try {
        const dataUrl = String(reader.result || '');
        const res = await api.dingtalkOcrIngest({
          image_base64: dataUrl,
          school_tag: schoolTag,
          source_name: sourceName,
        });
        if (res.created > 0) {
          onCreated();
          onClose();
        } else {
          setOcrHint(
            `已从截图识别 ${res.extracted_count} 条通知，均为已收录内容（重复 ${res.duplicates} 条）`,
          );
        }
      } catch (err: any) {
        setError(err.message || '钉钉截图识别失败');
      } finally {
        setOcrLoading(false);
      }
    };
    reader.onerror = () => {
      setOcrLoading(false);
      setError('读取图片文件失败');
    };
    reader.readAsDataURL(file);
  };

  const handlePaste = (e: React.ClipboardEvent) => {
    const items = e.clipboardData?.items;
    if (!items) return;
    for (let i = 0; i < items.length; i++) {
      const item = items[i];
      if (item.type.startsWith('image/')) {
        const file = item.getAsFile();
        if (file) {
          e.preventDefault();
          processScreenshotFile(file);
          return;
        }
      }
    }
  };

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (file) {
      processScreenshotFile(file);
    }
    e.target.value = '';
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    setSubmitting(true);
    try {
      const res = await api.manualIngest({
        url,
        title,
        content,
        school_tag: schoolTag,
        source_name: sourceName,
      });
      if (res.status === 'duplicate_raw') {
        setError('该链接或原文已在库中，无需重复添加。');
      } else {
        setUrl('');
        setTitle('');
        setContent('');
        onCreated();
        onClose();
      }
    } catch (err: any) {
      setError(err.message || '提交失败');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Modal open={open} onClose={onClose} className="max-w-lg">
      <div className="px-5 py-4 border-b border-slate-200 flex items-center justify-between">
        <ModalTitle className="text-sm font-bold text-slate-900 flex items-center gap-2">
          <PlusCircle className="w-4 h-4 text-slate-700" />
          手动录入通知 / 链接
        </ModalTitle>
        <button
          type="button"
          onClick={onClose}
          aria-label="关闭录入窗口"
          className="p-1.5 rounded-lg text-slate-400 hover:bg-slate-100 cursor-pointer"
        >
          <X className="w-4 h-4" />
        </button>
      </div>

      <form onSubmit={handleSubmit} onPaste={handlePaste} className="p-5 space-y-4 text-sm">
        {error && (
          <div
            role="alert"
            className="rounded-lg bg-rose-50 border border-rose-200 text-rose-700 px-3 py-2 text-xs"
          >
            {error}
          </div>
        )}
        {ocrHint && (
          <div className="rounded-lg bg-blue-50 border border-blue-200 text-blue-700 px-3 py-2 text-xs">
            {ocrHint}
          </div>
        )}

        <div className="rounded-lg border border-dashed border-slate-300 bg-slate-50/70 px-3.5 py-2.5 flex items-center justify-between gap-3">
          <div className="min-w-0 text-xs text-slate-600">
            <div className="font-medium text-slate-800">识别钉钉截图（工作通知 / 群公告）</div>
            <div className="text-[11px] text-slate-400">
              支持选择图片或直接在此窗口按 Ctrl+V 粘贴截图，自动拆分多条入库
            </div>
          </div>
          <input
            ref={fileInputRef}
            type="file"
            accept="image/*"
            onChange={handleFileChange}
            className="hidden"
          />
          <button
            type="button"
            disabled={ocrLoading}
            onClick={() => fileInputRef.current?.click()}
            className="shrink-0 inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-300 bg-white text-slate-700 text-xs font-medium hover:bg-slate-100 cursor-pointer disabled:opacity-50"
          >
            <ImagePlus className="w-3.5 h-3.5" />
            {ocrLoading ? '识别中...' : '选择截图'}
          </button>
        </div>

        <div className="grid grid-cols-2 gap-3">
          <div>
            <label htmlFor="manual-schoolTag" className="block text-xs text-slate-500 mb-1">
              归属分类
            </label>
            <select
              id="manual-schoolTag"
              value={schoolTag}
              onChange={(e) => setSchoolTag(e.target.value)}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
            >
              {categories.map((c) => (
                <option key={c.id} value={c.name}>
                  {c.name}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="manual-sourceName" className="block text-xs text-slate-500 mb-1">
              来源名称
            </label>
            <input
              id="manual-sourceName"
              type="text"
              value={sourceName}
              onChange={(e) => setSourceName(e.target.value)}
              placeholder="如：辅导员私聊"
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
            />
          </div>
        </div>

        <div>
          <label htmlFor="manual-url" className="block text-xs text-slate-500 mb-1">
            网页或公众号链接（选填，留空正文时自动抓取）
          </label>
          <input
            id="manual-url"
            type="url"
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            placeholder="https://..."
            className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
          />
        </div>

        <div>
          <label htmlFor="manual-title" className="block text-xs text-slate-500 mb-1">
            标题（选填）
          </label>
          <input
            id="manual-title"
            type="text"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
          />
        </div>

        <div>
          <label htmlFor="manual-content" className="block text-xs text-slate-500 mb-1">
            正文内容
          </label>
          <textarea
            id="manual-content"
            rows={4}
            value={content}
            onChange={(e) => setContent(e.target.value)}
            className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
          />
        </div>

        <div className="flex justify-end gap-2 pt-1">
          <button
            type="button"
            onClick={onClose}
            className="px-4 py-2 rounded-lg border border-slate-300 text-slate-600 text-xs cursor-pointer"
          >
            取消
          </button>
          <button
            type="submit"
            disabled={submitting}
            className="px-4 py-2 rounded-lg bg-slate-900 text-white text-xs font-medium cursor-pointer disabled:opacity-50"
          >
            {submitting ? '提取中...' : '提交'}
          </button>
        </div>
      </form>
    </Modal>
  );
};
