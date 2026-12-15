export type Role = "admin" | "operator" | "viewer";

export type User = {
  id: string;
  email: string;
  full_name: string;
  role: Role;
};

export type Source = {
  document_id: string;
  document_title: string;
  chunk_id: string;
  page_number: number | null;
  score: number | null;
  score_label: string;
  snippet: string;
  retrieval_mode: string;
};

export type UsageInfo = {
  input_tokens: number | null;
  output_tokens: number | null;
  estimated_cost_usd: number | null;
  cost_basis: string | null;
  cost_label?: string;
};

export type ChatResponse = {
  conversation_id: string;
  message_id?: string | null;
  content: string;
  demo_mode: boolean;
  provider_name: string | null;
  model_name: string | null;
  sources: Source[];
  retrieved_chunk_count: number;
  retrieval_mode: string | null;
  retrieval_notice: string | null;
  usage: UsageInfo;
  latency_ms: number | null;
  used_fallback: boolean;
  kind?: string;
  audio?: SpeechPayload;
};

export type SpeechPayload = {
  demo_mode: boolean;
  audio_id: string | null;
  audio_url: string | null;
  audio_base64: string | null;
  mime_type: string | null;
  message: string;
  streaming: boolean;
  duration_seconds?: number | null;
  duration_source?: string | null;
  provider_name?: string | null;
  voice?: string | null;
};

export type Provider = {
  id: string;
  name: string;
  vendor: string;
  vendor_label: string;
  capability: string;
  api_base_url: string;
  model_name: string;
  temperature: number | null;
  max_output_tokens: number | null;
  timeout_seconds: number;
  retry_count: number;
  enabled: boolean;
  is_default: boolean;
  is_fallback: boolean;
  extra_config: Record<string, unknown>;
  status: string;
  last_error: string | null;
  has_api_key: boolean;
  api_key_hint: string | null;
  voices: string[];
  tts_max_chars: number | null;
  supports_llm_stream: boolean;
  supports_tts_stream: boolean;
  supports_stt_stream: boolean;
  deprecated: boolean;
  notes: string;
};

export type Vendor = {
  key: string;
  display_name: string;
  default_base_url: string;
  capabilities: string[];
  default_models: Record<string, string>;
  voices: string[];
  tts_max_chars: number | null;
  deprecated: boolean;
  notes: string;
  supports_tts_stream: boolean;
  supports_stt_stream: boolean;
  supports_llm_stream: boolean;
};

export type Policy = {
  capability: string;
  default_provider_id: string | null;
  fallback_provider_id: string | null;
  privacy_fallback_allowed: boolean;
};

export type DocumentSummary = {
  id: string;
  title: string;
  filename: string;
  status: string;
  index_method: string | null;
  error_detail: string | null;
  chunk_count: number;
  chunk_size: number;
  chunk_overlap: number;
  embedding_model: string | null;
  collection_name: string | null;
  updated_at: string | null;
  created_at: string | null;
};

export type DocumentDetail = DocumentSummary & {
  chunks: Array<{
    id: string;
    chunk_index: number;
    page_number: number | null;
    char_count: number;
    content: string;
  }>;
};

export type ConversationSummary = {
  id: string;
  title: string;
  channel: string;
  created_at: string;
  updated_at: string;
};

export type ConversationMessage = {
  id: string;
  role: "user" | "assistant" | "system";
  content: string;
  sources: Source[];
  provider_name: string | null;
  model_name: string | null;
  demo_mode: boolean;
  retrieval_mode: string | null;
  input_tokens: number | null;
  output_tokens: number | null;
  estimated_cost_usd: number | null;
  cost_basis: string | null;
  latency_ms: number | null;
  used_fallback: boolean;
  created_at: string;
};

export type Settings = {
  chunk_size: number;
  chunk_overlap: number;
  top_k: number;
  tts_retention_hours: number;
  store_user_audio: boolean;
  autoplay: boolean;
  requests_per_minute: number;
  monthly_request_quota: number;
  recording_behavior?: string;
  clinical_notice?: string;
};
