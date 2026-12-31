export type Severity = 'critical' | 'high' | 'medium' | 'low' | 'informational';
export type Status = 'queued' | 'running' | 'awaiting_review' | 'completed' | 'completed_with_warnings' | 'failed' | 'cancelled';

export interface Workflow {
  id: string; filename: string; status: Status; current_node: string | null; page_count: number | null;
  overall_risk_score: number | null; risk_band: Severity | null; contract_type: string | null;
  provider: string; model: string; mock: boolean; error: string; attempt: number; batch_id: string | null;
  created_at: string | null; finished_at: string | null;
}
export interface PortfolioRow extends Workflow { findings: { type: string; score: number; severity: Severity }[]; conflicts: number; missing: number }
export interface Evidence { quote: string; page: number; char_start: number | null; char_end: number | null; status: string; match_ratio: number }
export interface Clause { id: string; clause_types: string[]; clause_type: string; evidence: Evidence; section: string | null; model_confidence: number | null; confidence: number; uncertain: boolean; found_by?: ('cuad_model' | 'language_model')[]; model_scores?: Record<string, number>; duplicate_of: string | null; review_status: string }
export interface Factor { name: string; delta: number; detail: string }
export interface Risk { clause_id: string; clause_type: string; domain: string; severity_score: number; severity: Severity; base_score: number; factors: Factor[]; likelihood?: 'likely' | 'possible' | 'remote' | null; likelihood_basis?: string; confidence: number; evidence: Evidence; reasoning: string; recommended_action: string; reasoning_source: string; rubric_version: string; reviewer_override: { original_score: number } | null }
export interface Missing { clause_type: string; status: string; importance: string; legal_risks: string; suggested_clause: string; suggested_clause_label: string; severity: Severity }
export interface Conflict { id: string; category: string; clause_ids: string[]; passages?: { quote: string; page: number; clause_id: string | null }[]; severity: Severity; explanation: string; suggested_resolution: string; detected_by: string; confidence: number }
export interface Negotiation { clause_id: string; clause_type: string; concern: string; consequences: string; priority: string; alternative_wording: string; trade_offs: string; fallback_position: string; questions_for_counterparty: string[]; label: string }
export interface Research { clause_id: string; summary: string; citations: { source_name: string; snippet: string; verified: boolean }[]; limitations: string }
export interface Protection { name: string; found: boolean; page: number | null; quote: string; note: string }
export interface Note { id: number; clause_id: string | null; page: number | null; body: string; author: string; created_at: string }
export interface Verification { passed: boolean; loop: number; checked: Record<string, number>; issues: { id: string; severity: string; message: string; action: string; target_id: string }[]; dropped_clause_ids: string[]; unresolved: number }
export interface Report {
  document_name: string; contract_type: string; executive_summary: string; overall_risk_score: number; overall_risk_band: Severity; overall_risk_missing_adder: number;
  risk_distribution: Record<string, number>; completeness_score: number; consistency_score: number;
  metadata: { parties: string[]; agreement_date: string | null; governing_law: string | null; page_count: number };
  quality: { grade: string; score: number; issues: string[]; ocr_used: boolean };
  clauses: Clause[]; risks: Risk[]; missing_clauses: Missing[]; conflicts: Conflict[]; research: Research[]; negotiation: Negotiation[]; verification: Verification;
  run: { provider: string; model: string; mock: boolean; duration_s: number | null; usage: { llm_calls: number; prompt_tokens: number; completion_tokens: number; token_source: string; estimated_cost_usd: number | null }; warnings: string[] };
  recommendations: string[]; disclaimer: string; extractor?: { name: string | null }; protections?: Protection[]; quality_checks?: { name: string; passed: boolean; detail: string }[];
}
export interface RunEvent { id: number; ts: string; type: string; node: string; data: Record<string, any> }
export interface Graph { nodes: { id: string }[]; edges: { source: string; target: string; conditional: boolean }[] }
export interface Box { x: number; y: number; w: number; h: number }
export interface EvidenceMap { pages: { page: number; width: number; height: number }[]; items: Record<string, { page: number; boxes: Box[]; matched: number }> }
export interface PendingReview { request: { reasons: string[]; flagged_clause_ids: string[] } | null; clauses: Clause[]; risks: Risk[]; missing: Missing[]; conflicts: Conflict[]; negotiation: Negotiation[]; verification: Verification }
export interface Health { status: string; version: string; provider: string; model: string; mock: boolean }
export interface Settings { preferences: { human_review: string; enable_research: boolean; enable_negotiation: boolean; max_verification_loops: number; retention_days: number }; runtime: Record<string, any>; note: string }

export interface PRF { precision: number; recall: number; f1: number }
export interface CatScore extends PRF { category: string; threshold: number; annotations: number; predictions: number; tp: number; fp: number; fn: number; aupr: number; exact: PRF; presence: PRF & { tp: number; fp: number; fn: number; tn: number } }
export interface Bench {
  model: string; split: 'validation' | 'test'; created_at: string; contracts: number; annotations: number; seconds_per_contract: number; hardware: string; aupr: number; precision_at_80_recall: number; precision_at_90_recall: number;
  spans: { micro: PRF; macro: PRF }; exact_spans: { micro: PRF; macro: PRF }; presence: { micro: PRF; macro: PRF }; calibration: { bins: { from: number; to: number; predictions: number; mean_confidence: number; correct: number }[]; expected_calibration_error: number };
  curve: { threshold: number; precision: number | null; recall: number }[]; per_category: CatScore[]; training: Record<string, any>;
}
export interface Evaluation { runs: Bench[]; published: { model: string; aupr: number; precision_at_80_recall: number }[]; retrieval: { library_passages: number; queries: number; relevance: string; results: { method: string; precision_at_5: number; mrr_at_5: number; ndcg_at_5: number; ms_per_query: number }[] } | null; active_model: string | null; installed_models: string[]; test_runs: { model: string; created_at: string }[] }
export type Split = 'train' | 'validation' | 'test' | 'excluded';
export interface CatStat { name: string; annotations: number; contracts: number; share_of_contracts: number; characters: { median?: number; max?: number }; by_split: Record<Split, { annotations: number; contracts: number }> }
export interface Dataset {
  provenance: { commit: string; downloaded_at: string; license: string; license_url: string; attribution: string; source: string; files: Record<string, { sha256: string; bytes: number }>; citation: { title: string; authors: string[]; arxiv: string; homepage: string } } | null;
  statistics: { contracts: number; annotations: number; categories: number; words: number; contract_characters: Record<string, number>; annotations_per_contract: Record<string, number>; spans_with_several_categories: number; splits: Record<Split, { contracts: number; annotations: number }>; per_category: CatStat[] } | null;
  categories: { name: string; description: string; answer_format: string; group: string; kind: string }[] | null; validation: Record<string, any>; contracts_available: boolean; active_model: string | null; installed_models: string[]; example_passages: number;
}
export interface DsRow { id: number; title: string; split: Split; characters: number; annotations: number; categories: string[] }
export interface DsContract extends DsRow { start: number; end: number; text: string; annotations: any; predictions: { category: string; start: number; end: number; score: number; matches: boolean }[] | null; model: string | null }
