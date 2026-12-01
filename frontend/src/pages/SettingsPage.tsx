import React, { useEffect, useState } from 'react';
import { Bell, Bot, Filter, Save, Send, Shield } from 'lucide-react';
import { api } from '../api';
import type { ReminderLogItem } from '../types';
import { formatShortDateTime } from '../utils/time';

const LLM_PRESETS = [
  {
    label: 'DeepSeek',
    baseUrl: 'https://api.deepseek.com/v1',
    model: 'deepseek-chat',
  },
  {
    label: '通义千问',
    baseUrl: 'https://dashscope.aliyuncs.com/compatible-mode/v1',
    model: 'qwen-plus',
  },
  {
    label: '硅基流动',
    baseUrl: 'https://api.siliconflow.cn/v1',
    model: 'deepseek-ai/DeepSeek-V3',
  },
  {
    label: 'Gemini',
    baseUrl: 'https://generativelanguage.googleapis.com/v1beta/openai/',
    model: 'gemini-2.5-flash',
  },
];

export const SettingsPage: React.FC = () => {
  const [form, setForm] = useState<Record<string, string>>({});
  const [logs, setLogs] = useState<ReminderLogItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [testingQq, setTestingQq] = useState(false);
  const [toast, setToast] = useState('');

  const load = async () => {
    setLoading(true);
    try {
      const data = await api.getSettings();
      setForm(data.settings);
      setLogs(data.recent_reminders);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  const updateField = (k: string, v: string) => {
    setForm((prev) => ({ ...prev, [k]: v }));
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setToast('');
    try {
      await api.saveSettings(form);
      setToast('已保存');
    } catch (err: any) {
      setToast(`保存失败：${err.message}`);
    } finally {
      setSaving(false);
    }
  };

  const handleTestQq = async () => {
    setTestingQq(true);
    setToast('');
    try {
      await api.saveSettings(form);
      const res = await api.testQqPush();
      setToast(res.ok ? '测试 QQ 消息已发送' : `发送失败：${res.error}`);
      load();
    } catch (err: any) {
      setToast(`请求失败：${err.message}`);
    } finally {
      setTestingQq(false);
    }
  };

  if (loading) {
    return <div className="p-8 text-center text-sm text-slate-400">加载中...</div>;
  }

  return (
    <div className="max-w-4xl mx-auto p-4 sm:p-6 space-y-6">
      {toast && (
        <div className="rounded-xl bg-slate-900 text-white px-4 py-2.5 text-xs">
          {toast}
        </div>
      )}

      <form onSubmit={handleSave} className="space-y-5">
        {/* Section 1: Cloud LLM (Used for semantic dedup & ambiguous notice classification) */}
        <section className="bg-white rounded-xl border border-slate-200 p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-semibold text-slate-900 flex items-center gap-2">
              <Bot className="w-4 h-4 text-slate-600" />
              大模型配置（用于 AI 去重判别、时间提取与疑难通知分类）
            </h3>
            <div className="flex flex-wrap gap-1.5">
              {LLM_PRESETS.map((p) => (
                <button
                  key={p.label}
                  type="button"
                  onClick={() => {
                    updateField('llm_base_url', p.baseUrl);
                    updateField('llm_model', p.model);
                  }}
                  className="text-xs px-2.5 py-1 rounded bg-slate-100 text-slate-600 hover:bg-slate-200 cursor-pointer"
                >
                  {p.label}
                </button>
              ))}
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 text-sm">
            <div>
              <label htmlFor="settings-llm_base_url" className="block text-xs text-slate-500 mb-1">API Base URL</label>
              <input id="settings-llm_base_url"
                type="text"
                value={form.llm_base_url || ''}
                onChange={(e) => updateField('llm_base_url', e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
            <div>
              <label htmlFor="settings-llm_model" className="block text-xs text-slate-500 mb-1">Model</label>
              <input id="settings-llm_model"
                type="text"
                value={form.llm_model || ''}
                onChange={(e) => updateField('llm_model', e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
            <div className="sm:col-span-2">
              <label htmlFor="settings-llm_api_key" className="block text-xs text-slate-500 mb-1">API Key</label>
              <input id="settings-llm_api_key"
                type="password"
                value={form.llm_api_key || ''}
                onChange={(e) => updateField('llm_api_key', e.target.value)}
                placeholder="sk-..."
                className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm font-mono"
              />
            </div>
          </div>
        </section>

        {/* Section 2: Saved Keywords & Auto-Cleanup Retention */}
        <section className="bg-white rounded-xl border border-slate-200 p-5 space-y-4">
          <div>
            <h3 className="text-sm font-semibold text-slate-900 flex items-center gap-2">
              <Filter className="w-4 h-4 text-slate-600" />
              通知性质预判关键词与自动清理周期
            </h3>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 text-sm">
            <div className="sm:col-span-2">
              <label htmlFor="settings-retention_days" className="block text-xs text-slate-500 mb-1">
                未保存通知自动清除天数（按采集时间起算，默认 180 天即半年；「已保存」状态的通知永久保留；填 0 则不自动清除）
              </label>
              <input id="settings-retention_days"
                type="number"
                min={0}
                value={form.retention_days ?? '180'}
                onChange={(e) => updateField('retention_days', e.target.value)}
                className="w-full sm:w-56 rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
            <div>
              <label htmlFor="settings-announcement_keywords" className="block text-xs text-slate-500 mb-1">
                单纯公示/声明关键词（命中归入「公示声明」，不生成打扰性截止提醒）
              </label>
              <textarea id="settings-announcement_keywords"
                rows={4}
                value={form.announcement_keywords || ''}
                onChange={(e) => updateField('announcement_keywords', e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs leading-relaxed"
              />
            </div>
            <div>
              <label htmlFor="settings-actionable_keywords" className="block text-xs text-slate-500 mb-1">
                需处理事项关键词（命中归入「需处理」）
              </label>
              <textarea id="settings-actionable_keywords"
                rows={4}
                value={form.actionable_keywords || ''}
                onChange={(e) => updateField('actionable_keywords', e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs leading-relaxed"
              />
            </div>
          </div>
        </section>

        {/* Section 3: NapCat QQ Reminder */}
        <section className="bg-white rounded-xl border border-slate-200 p-5 space-y-4">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-slate-900 flex items-center gap-2">
              <Bell className="w-4 h-4 text-slate-600" />
              NapCat QQ 提醒推送
            </h3>
            <button
              type="button"
              disabled={testingQq}
              onClick={handleTestQq}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-300 text-slate-700 text-xs hover:bg-slate-50 cursor-pointer"
            >
              <Send className="w-3.5 h-3.5" />
              {testingQq ? '发送中...' : '测试发送'}
            </button>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 text-sm">
            <div>
              <label htmlFor="settings-napcat_http_url" className="block text-xs text-slate-500 mb-1">NapCat HTTP 地址</label>
              <input id="settings-napcat_http_url"
                type="text"
                value={form.napcat_http_url || ''}
                onChange={(e) => updateField('napcat_http_url', e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
            <div>
              <label htmlFor="settings-napcat_token" className="block text-xs text-slate-500 mb-1">NapCat Token（选填）</label>
              <input id="settings-napcat_token"
                type="password"
                value={form.napcat_token || ''}
                onChange={(e) => updateField('napcat_token', e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
            <div>
              <label htmlFor="settings-remind_target_type" className="block text-xs text-slate-500 mb-1">提醒方式</label>
              <select id="settings-remind_target_type"
                value={form.remind_target_type || 'private'}
                onChange={(e) => updateField('remind_target_type', e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              >
                <option value="private">私聊个人 QQ</option>
                <option value="group">发送到提醒群</option>
              </select>
            </div>
            <div>
              <label htmlFor="settings-remind_qq_target" className="block text-xs text-slate-500 mb-1">目标 QQ 号 / 群号</label>
              <input id="settings-remind_qq_target"
                type="text"
                value={form.remind_qq_target || ''}
                onChange={(e) => updateField('remind_qq_target', e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
            <div>
              <label htmlFor="settings-remind_hours" className="block text-xs text-slate-500 mb-1">提前提醒小时数</label>
              <input id="settings-remind_hours"
                type="text"
                value={form.remind_hours || '[24, 3]'}
                onChange={(e) => updateField('remind_hours', e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm font-mono"
              />
            </div>
          </div>
        </section>

        {/* Section 4: Whitelists & Security */}
        <section className="bg-white rounded-xl border border-slate-200 p-5 space-y-4">
          <h3 className="text-sm font-semibold text-slate-900 flex items-center gap-2">
            <Shield className="w-4 h-4 text-slate-600" />
            群聊 / 公众号白名单与 WeFlow 连接
          </h3>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 text-sm">
            <div>
              <label htmlFor="settings-weflow_base_url" className="block text-xs text-slate-500 mb-1">WeFlow 本地地址</label>
              <input id="settings-weflow_base_url"
                type="text"
                value={form.weflow_base_url || ''}
                onChange={(e) => updateField('weflow_base_url', e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
            <div>
              <label htmlFor="settings-weflow_poll_enabled" className="block text-xs text-slate-500 mb-1">本机 WeFlow 自动轮询</label>
              <select id="settings-weflow_poll_enabled"
                value={form.weflow_poll_enabled || 'false'}
                onChange={(e) => updateField('weflow_poll_enabled', e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              >
                <option value="false">关闭</option>
                <option value="true">开启</option>
              </select>
            </div>
            <div>
              <label htmlFor="settings-dingtalk_poll_enabled" className="block text-xs text-slate-500 mb-1">本机钉钉窗口自动采集</label>
              <select id="settings-dingtalk_poll_enabled"
                value={form.dingtalk_poll_enabled || 'true'}
                onChange={(e) => updateField('dingtalk_poll_enabled', e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              >
                <option value="true">开启</option>
                <option value="false">关闭</option>
              </select>
            </div>
            <div>
              <label htmlFor="settings-dingtalk_session_whitelist" className="block text-xs text-slate-500 mb-1">钉钉会话/群白名单</label>
              <input id="settings-dingtalk_session_whitelist"
                type="text"
                value={form.dingtalk_session_whitelist || ''}
                onChange={(e) => updateField('dingtalk_session_whitelist', e.target.value)}
                placeholder="逗号分隔，留空为全部"
                className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
            <div className="sm:col-span-2">
              <label htmlFor="settings-qq_group_whitelist" className="block text-xs text-slate-500 mb-1">QQ 群号白名单</label>
              <input id="settings-qq_group_whitelist"
                type="text"
                value={form.qq_group_whitelist || ''}
                onChange={(e) => updateField('qq_group_whitelist', e.target.value)}
                placeholder="逗号分隔，留空为接收全部"
                className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
            <div>
              <label htmlFor="settings-wechat_group_whitelist" className="block text-xs text-slate-500 mb-1">微信群白名单</label>
              <textarea id="settings-wechat_group_whitelist"
                rows={2}
                value={form.wechat_group_whitelist || ''}
                onChange={(e) => updateField('wechat_group_whitelist', e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
              />
            </div>
            <div>
              <label htmlFor="settings-wechat_mp_whitelist" className="block text-xs text-slate-500 mb-1">关注公众号白名单</label>
              <textarea id="settings-wechat_mp_whitelist"
                rows={2}
                value={form.wechat_mp_whitelist || ''}
                onChange={(e) => updateField('wechat_mp_whitelist', e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
              />
            </div>
            <div>
              <label htmlFor="settings-api_token" className="block text-xs text-slate-500 mb-1">接口密钥 (X-API-Token)</label>
              <input id="settings-api_token"
                type="text"
                value={form.api_token || ''}
                onChange={(e) => updateField('api_token', e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm font-mono"
              />
            </div>
          </div>
        </section>

        <div className="flex justify-end">
          <button
            type="submit"
            disabled={saving}
            className="inline-flex items-center gap-2 px-5 py-2 rounded-lg bg-slate-900 text-white text-xs font-medium hover:bg-slate-800 cursor-pointer disabled:opacity-50"
          >
            <Save className="w-3.5 h-3.5" />
            {saving ? '保存中...' : '保存设置'}
          </button>
        </div>
      </form>

      {logs.length > 0 && (
        <section className="bg-white rounded-xl border border-slate-200 p-5 space-y-2">
          <h3 className="text-xs font-semibold text-slate-700">最近推送日志</h3>
          <div className="divide-y divide-slate-100 text-xs">
            {logs.map((lg) => (
              <div key={lg.id} className="py-1.5 flex items-center justify-between gap-2 text-slate-500">
                <span>
                  #{lg.card_id} · {lg.remind_type}
                  {lg.error_msg && ` (${lg.error_msg})`}
                </span>
                <span>{formatShortDateTime(lg.sent_at)}</span>
              </div>
            ))}
          </div>
        </section>
      )}
    </div>
  );
};
