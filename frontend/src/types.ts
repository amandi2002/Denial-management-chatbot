export interface CodeInfo {
  ref: string;
  code_type: "GROUP" | "CARC" | "RARC";
  code: string;
  found: boolean;
  description: string | null;
  verification_status: string;
  note: string | null;
}

export interface Source {
  ref: string;
  chunk_id: string;
  title: string;
  policy_number: string | null;
  payer: string;
  doc_role: string;
  page_or_section: string;
  effective_from: string | null;
  effective_to: string | null;
  url: string;
  scope: string;
  excerpt: string;
  matched_by: string[];
}

export interface Fix {
  ref?: string;
  id?: number;
  fix_ref: string;
  payer: string;
  plan_type: string | null;
  state: string | null;
  group_code: string | null;
  carc: string | null;
  rarcs: string[];
  category: string | null;
  root_cause: string;
  fix_applied: string;
  documents_used: string | null;
  outcome: string;
  outcome_label: string;
  resolved_on: string | null;
  notes: string | null;
  data_origin: "synthetic" | "internal";
  same_payer?: boolean;
  match_reasons?: string[];
}

export interface QueryContext {
  payer: string | null;
  plan_type: string | null;
  state: string | null;
  group_code: string | null;
  carc: string | null;
  rarcs: string[];
  procedure_codes: string[];
  service_date: string | null;
}

export interface Details {
  context: QueryContext;
  categories: string[];
  codes: CodeInfo[];
  sources: Source[];
  fixes: Fix[];
  notices: string[];
  warnings: string[];
  excluded: string[];
  retrieval_notes: string[];
  generation_mode?: "llm" | "fallback";
  model?: string | null;
  timings?: { generation_ms: number; total_ms: number };
  tokens?: { prompt: number | null; output: number | null; per_second: number | null };
}

export interface ChatMessage {
  id: number | string;
  role: "user" | "assistant";
  content: string;
  details: Details | null;
  model?: string | null;
  latency_ms?: number | null;
  created_at?: string;
  pending?: boolean;
  status?: string;
  error?: string;
}

export interface ConversationSummary {
  id: number;
  title: string;
  updated_at: string;
  messages: number;
}

export interface HealthComponent {
  name: string;
  status: "ok" | "degraded" | "unavailable";
  detail: string;
}
