export interface FlexCard {
  card_type:
    | "product_value"
    | "bundle_quote"
    | "promptpay_qr"
    | "payment_receipt"
    | "tracking_status"
    | "delay_apology"
    | "return_resolution";
  alt_text: string;
  title: string;
  subtitle?: string;
  badges: string[];
  rows: Array<{ label: string; value: string }>;
  highlight_text?: string;
  cta_label?: string;
  cta_action?: string;
  raw_flex_json?: Record<string, unknown>;
}

export interface ChatMessage {
  id: number;
  session_id: string;
  channel: string;
  role: "user" | "assistant" | "system";
  content: string;
  flex_cards: FlexCard[];
  citations: string[];
  metadata: Record<string, unknown>;
  created_at: string;
}

export interface PiiFinding {
  entity_type: string;
  raw_preview: string;
  masked_value: string;
  action: string;
}

export interface PdpaDiff {
  turn_id: string;
  raw_text: string;
  masked_text: string;
  findings: PiiFinding[];
  gateway_mode: string;
  gateway_action: string;
  audit_hash: string;
  crm_rehydrated: boolean;
  rehydrated_fields: string[];
  cost_thb: number;
}

export interface TraceSpan {
  span_id: string;
  trace_id: string;
  parent_span_id?: string | null;
  name: string;
  status: string;
  start_ms: number;
  duration_ms: number;
  attributes: Record<string, unknown>;
  citations: string[];
}

export interface OrderRecord {
  order_id: string;
  customer_id: string;
  sku_summary: string;
  total_thb: string;
  status: string;
  courier?: string | null;
  tracking_no?: string | null;
  tracking_stage?: string | null;
  delivered_days_ago?: number | null;
  voucher_code?: string | null;
  updated_at: string;
}

export interface CrmRecord {
  id: number;
  session_id: string;
  customer_id: string;
  order_id: string;
  rehydrated_data: Record<string, string>;
  created_at: string;
}

export interface BudgetStatus {
  shop_id: string;
  shop_name: string;
  daily_cap_thb: number;
  spent_today_thb: number;
  remaining_thb: number;
  utilization_pct: number;
  degraded: boolean;
  turns_count: number;
  degraded_turns_count: number;
}

export interface SessionState {
  session_id: string;
  customer_id: string;
  active_channel: "tiktok_comment" | "tiktok_dm" | "line_oa";
  tiktok_handle?: string | null;
  line_user_id?: string | null;
  pending_handoff_token?: string | null;
  active_sku_id: string;
  hitl_status: "none" | "pending" | "resolved";
  hitl_payload: Record<string, unknown>;
}

export interface FullConsoleState {
  session: SessionState;
  messages: ChatMessage[];
  orders: OrderRecord[];
  crm_records: CrmRecord[];
  pdpa_diffs: PdpaDiff[];
  trace_spans: TraceSpan[];
  return_case?: Record<string, unknown> | null;
  budget: BudgetStatus;
  gateway: {
    mode: string;
    live_reachable: boolean;
    url: string;
    langfuse_enabled: boolean;
  };
}
