export interface DeadlineNode {
  type: string;
  time: string | null;
  raw_text: string;
  is_uncertain: boolean;
}

export interface PeerCardBrief {
  id: number;
  title: string;
  summary: string;
  channel_name: string;
  school_tag: string;
  source_type: string;
  primary_deadline: string | null;
  status: string;
}

export interface CardRelationItem {
  id: number;
  relation_type: 'duplicate_candidate' | 'update_candidate';
  role: 'newer' | 'older';
  similarity_score: number;
  diff_note: string;
  suggested_deadline: string | null;
  resolution: 'pending' | 'merged' | 'applied_update' | 'dismissed';
  peer_card: PeerCardBrief | null;
}

export interface AttachmentItem {
  name: string;
  url: string;
  kind: 'file' | 'image';
}

export interface RawMessageDetail {
  id: number;
  external_id: string;
  title: string;
  raw_content: string;
  raw_html: string;
  sender_name: string;
  source_url: string;
  attachments: AttachmentItem[];
  published_at: string | null;
  collected_at: string | null;
}

export type CardStatus = 'unread' | 'read' | 'done' | 'saved';

export interface NoticeCard {
  id: number;
  raw_message_id: number;
  channel_id: number | null;
  channel_name: string;
  school_tag: string;
  source_type: string;
  source_url: string;
  notice_type: 'actionable' | 'announcement';
  title: string;
  summary: string;
  category: string;
  target_audience: string;
  action_required: string;
  deadlines: DeadlineNode[];
  primary_deadline: string | null;
  has_uncertain_time: boolean;
  status: CardStatus;
  manual_edited: boolean;
  published_at: string | null;
  collected_at: string | null;
  created_at: string | null;
  updated_at: string | null;
  relations: CardRelationItem[];
  raw_message?: RawMessageDetail | null;
}

export interface CardStats {
  total_active: number;
  actionable_count: number;
  announcement_count: number;
  unread_count: number;
  read_count: number;
  done_count: number;
  saved_count: number;
  urgent_48h_count: number;
  ddl_total_count: number;
  pending_relations_count: number;
}

export interface SourceCategory {
  id: number;
  name: string;
  sort_order: number;
}

export interface SourceChannel {
  id: number;
  source_type: string;
  name: string;
  school_tag: string;
  enabled: boolean;
  config: Record<string, any>;
  status: 'idle' | 'ok' | 'error' | 'auth_expired' | 'offline';
  last_check_at: string | null;
  last_success_at: string | null;
  last_error: string | null;
  created_at: string | null;
}

export interface ReminderLogItem {
  id: number;
  card_id: number;
  remind_type: string;
  status: string;
  error_msg: string;
  sent_at: string | null;
}
