export type Mode = "active" | "quiet" | "away";
export type Availability = "open" | "slow";
export type Medium = "voice_note" | "call" | "video" | "text" | "in_person" | "other";
export type Layer = 5 | 15 | 50 | 150;
export type ReachKind = "whatsapp" | "telegram" | "signal" | "sms" | "phone" | "facetime" | "email";

export interface Me {
  id: string;
  display_name: string;
  email: string | null;
  is_guest: boolean;
  timezone: string;
  digest: { time: string; frequency: "daily" | "weekly"; weekday: number };
  quiet_hours: { start: string | null; end: string | null };
  mode: Mode;
  onboarded: boolean;
  has_passkey: boolean;
  deletion_scheduled_for: string | null;
  contact_limit: number;
}

export interface LayerInfo {
  size: Layer;
  label: string;
  description: string;
  default_cadence_days: number;
}

export interface PublicConfig {
  env: string;
  app_name: string;
  vapid_public_key: string | null;
  telegram_bot_username: string | null;
  contact_limit: number;
  deletion_grace_days: number;
  dpo: { name: string; email: string };
  layers: LayerInfo[];
}

export interface ReachAction {
  medium: Medium;
  label: string;
  url: string;
}

export interface FriendStatus {
  availability: Availability;
  life_update: string | null;
}

export interface Person {
  id: string;
  display_name: string;
  layer: Layer;
  layer_label: string;
  cadence_days: number;
  cadence_description: string;
  private_cadence_days: number;
  state: "due" | "soon" | "later" | "resting";
  next_around: string;
  last_catch_up_on: string | null;
  resting: { label: string; until: string | null; by_me: boolean } | null;
  reach: { kind: ReachKind; handle: string | null; actions: ReachAction[] } | null;
  shared: boolean;
  connection_id: string | null;
  friend_name: string | null;
  friend_status: FriendStatus | null;
  invite: { state: "none" | "sent" | "cooldown" | "connected"; expires_at: string | null; can_invite_after: string | null };
  pending_catch_up_id: string | null;
  suggest_slower: boolean;
}

export interface HistoryItem {
  id: string;
  occurred_on: string;
  medium: Medium | null;
  shared: boolean;
  logged_by_me: boolean;
  both_logged: boolean;
}

export interface ConnectionInfo {
  id: string;
  active: boolean;
  my_preferred_cadence_days: number;
  shared_cadence_days: number;
  effective_cadence_days: number;
  allow_nudges: boolean;
  share_status: boolean;
  paused_by_me: boolean;
  paused_until: string | null;
  can_send_nudge: boolean;
  nudges_welcome: boolean;
  goodbye_note: string | null;
}

export interface PersonDetail extends Person {
  notes: string | null;
  history: HistoryItem[];
  connection: ConnectionInfo | null;
}

export interface PeopleResponse {
  people: Person[];
  limit: number;
  layers: LayerInfo[];
}

export interface Today {
  greeting: string;
  mode: Mode;
  people_count: number;
  due: Person[];
  more_due: number;
  upcoming: Person[];
  confirmations: { id: string; contact_id: string; name: string; medium: Medium | null; occurred_on: string }[];
  nudges: { id: string; from: string; at: string }[];
  slower: { id: string; name: string }[];
  caught_up_this_month: number;
  caught_up_line: string | null;
  reassurance: string;
}

export interface StatusInfo {
  availability: Availability;
  life_update: string | null;
  friends_see: FriendStatus;
  visible_to_friends_by: string | null;
  mode: Mode;
}

export interface Channel {
  id: string;
  kind: "webpush" | "email" | "telegram";
  label: string | null;
  enabled: boolean;
  verified: boolean;
  primary: boolean;
  last_error: string | null;
  created_at: string;
  /** For web push: lets this browser recognise its own subscription. */
  endpoint_hash: string | null;
}

export interface InviteCreated {
  id: string;
  url: string;
  share_text: string;
  expires_at: string;
}
