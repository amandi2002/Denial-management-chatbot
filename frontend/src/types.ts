export type CodeType = "GROUP" | "CARC" | "RARC" | "ICD-10-CM" | "CPT" | "HCPCS" | "MODIFIER";

export interface CodeInfo {
  ref: string;
  code_type: CodeType;
  code: string;
  found: boolean;
  description: string | null;
  verification_status: string;
  note: string | null;
  notes?: string | null;
  version_label?: string | null;
  source_url?: string | null;
  valid_to?: string | null;
}

export type EvidenceType = "official_summary" | "payer_document" | "internal_guidance" | "general_reference";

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
  source_id?: string;
  evidence_type?: EvidenceType;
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
  procedure?: string | null;
  diagnosis?: string | null;
  modifiers?: string[];
  workflow?: string | null;
  setting?: string | null;
  service?: string | null;
  linked_note?: string | null;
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
  diagnosis_codes?: string[];
  modifiers?: string[];
  setting?: string | null;
}

export interface ClaimLine {
  workflow: string | null;
  setting: string | null;
  procedures: string[];
  diagnoses: string[];
  modifiers: string[];
  case_search: "claim_line" | "keyword";
}

export interface Scenario {
  question: string;
  code: string;
  service: string | null;
  payer: string;
  setting: string | null;
  dx: string | null;
  denial: string;
  cases: { fix_ref: string; outcome: string }[];
}

export interface Workflow {
  key: string;
  title: string;
  cases: number;
  settings: Record<string, number>;
  codes: { code: string; service: string | null }[];
  scenarios: Scenario[];
}

export interface Catalog {
  workflows: Workflow[];
  diagnoses: { code: string; description: string; note: string | null; version: string; valid_from: string | null; valid_to: string | null }[];
  modifiers: { code: string; description: string; note: string | null }[];
  suggested: { label: string; question: string; follow_up?: string }[];
}

export interface Details {
  context: QueryContext;
  claim_line?: ClaimLine;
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
