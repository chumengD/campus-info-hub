import type {
  CardStats,
  NoticeCard,
  ReminderLogItem,
  SourceCategory,
  SourceChannel,
} from './types';

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(path, {
    headers: {
      'Content-Type': 'application/json',
      ...(init?.headers || {}),
    },
    ...init,
  });
  if (!resp.ok) {
    let errText = `HTTP ${resp.status}`;
    try {
      const data = await resp.json();
      errText = data.detail || data.error || errText;
    } catch {
      // ignore
    }
    throw new Error(errText);
  }
  return resp.json();
}

export const api = {
  getStats: () => request<CardStats>('/api/cards/stats'),

  listCards: (params: Record<string, string | number | boolean | undefined>) => {
    const usp = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== '' && v !== false) {
        usp.set(k, String(v));
      }
    });
    return request<{ items: NoticeCard[] }>(`/api/cards?${usp.toString()}`);
  },

  getCardDetail: (id: number) => request<NoticeCard>(`/api/cards/${id}`),

  patchCard: (id: number, body: Record<string, any>) =>
    request<NoticeCard>(`/api/cards/${id}`, {
      method: 'PATCH',
      body: JSON.stringify(body),
    }),

  deleteCard: (id: number) =>
    request<{ ok: boolean }>(`/api/cards/${id}`, { method: 'DELETE' }),

  resolveRelation: (
    relationId: number,
    action: 'merge_duplicate' | 'apply_update' | 'dismiss',
  ) =>
    request<{ ok: boolean; resolution: string }>(
      `/api/cards/relations/${relationId}/resolve`,
      {
        method: 'POST',
        body: JSON.stringify({ action }),
      },
    ),

  manualIngest: (body: {
    title?: string;
    content?: string;
    url?: string;
    school_tag?: string;
    source_name?: string;
  }) =>
    request<{ status: string; card_id?: number; relations_found?: number }>(
      '/api/ingest/manual',
      {
        method: 'POST',
        body: JSON.stringify(body),
      },
    ),

  dingtalkOcrIngest: (body: {
    image_base64: string;
    school_tag?: string;
    source_name?: string;
    crop_right_pane?: boolean;
  }) =>
    request<{
      ok: boolean;
      extracted_count: number;
      created: number;
      duplicates: number;
      skipped: number;
      created_card_ids: number[];
    }>('/api/ingest/dingtalk/ocr-image', {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  listSources: () =>
    request<{
      categories: SourceCategory[];
      items: SourceChannel[];
      group_buffer_pending: number;
    }>('/api/sources'),

  createCategory: (name: string) =>
    request<SourceCategory>('/api/sources/categories', {
      method: 'POST',
      body: JSON.stringify({ name }),
    }),

  renameCategory: (id: number, name: string) =>
    request<SourceCategory>(`/api/sources/categories/${id}`, {
      method: 'PATCH',
      body: JSON.stringify({ name }),
    }),

  deleteCategory: (id: number, deleteSources = false) =>
    request<{ ok: boolean }>(
      `/api/sources/categories/${id}?delete_sources=${deleteSources}`,
      { method: 'DELETE' },
    ),

  createSource: (body: {
    source_type: string;
    name: string;
    school_tag: string;
    enabled: boolean;
    config: Record<string, any>;
  }) =>
    request<SourceChannel>('/api/sources', {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  updateSource: (id: number, body: Record<string, any>) =>
    request<SourceChannel>(`/api/sources/${id}`, {
      method: 'PATCH',
      body: JSON.stringify(body),
    }),

  deleteSource: (id: number) =>
    request<{ ok: boolean }>(`/api/sources/${id}`, { method: 'DELETE' }),

  syncSource: (id: number) =>
    request<{ channel: SourceChannel; result: Record<string, any> }>(
      `/api/sources/${id}/sync`,
      { method: 'POST' },
    ),

  syncAllSources: () =>
    request<{ ok: boolean; results: any[]; flushed_group_windows: number }>(
      '/api/sources/sync-all',
      { method: 'POST' },
    ),

  batchToggleSchool: (school_tag: string, enabled: boolean) =>
    request<{ ok: boolean; updated: number }>('/api/sources/batch-toggle', {
      method: 'POST',
      body: JSON.stringify({ school_tag, enabled }),
    }),

  syncSchoolGroup: (school_tag: string) =>
    request<{ ok: boolean; results: any[] }>('/api/sources/sync-group', {
      method: 'POST',
      body: JSON.stringify({ school_tag }),
    }),

  getSettings: () =>
    request<{ settings: Record<string, string>; recent_reminders: ReminderLogItem[] }>(
      '/api/settings',
    ),

  saveSettings: (settings: Record<string, string>) =>
    request<{ ok: boolean; settings: Record<string, string>; purged_count?: number }>(
      '/api/settings',
      {
        method: 'PUT',
        body: JSON.stringify({ settings }),
      },
    ),

  testQqPush: () =>
    request<{ ok: boolean; error: string }>('/api/settings/test-qq', {
      method: 'POST',
    }),
};
