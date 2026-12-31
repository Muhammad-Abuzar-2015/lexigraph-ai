import type { RunEvent } from './types';

const LABEL: Record<string, string> = { ingest: 'Reading the document', extraction: 'Clause extraction', analysis: 'Analysis', verify: 'Verification', negotiation: 'Negotiation', human_review: 'Your review', reporting: 'The report', fail: 'The failure handler' };
export type NodeStatus = 'idle' | 'running' | 'completed' | 'failed' | 'paused';
export interface NodeRun { status: NodeStatus; runs: number; ms: number; retries: number; tools: number; llm: number; tokens: number; error?: string }
export interface RunState { nodes: Record<string, NodeRun>; routes: { target: string; reason: string; n: number }[]; live: string | null; paused: boolean; over: boolean; now: RunEvent | null }
const fresh = (): NodeRun => ({ status: 'idle', runs: 0, ms: 0, retries: 0, tools: 0, llm: 0, tokens: 0 });

/** Rebuilds the run at any point from its recorded events. The live view and the replay both use this; nothing is timed or invented by the UI. */
export function runAt(events: RunEvent[], upto = events.length): RunState {
  const s: RunState = { nodes: {}, routes: [], live: null, paused: false, over: false, now: events[upto - 1] ?? null };
  const at = (n: string) => (s.nodes[n] ??= fresh());
  for (const e of events.slice(0, upto)) {
    const d = e.data ?? {};
    switch (e.type) {
      case 'workflow_started': case 'workflow_resumed': s.paused = false; s.over = false; break;
      case 'route': s.routes.push({ target: d.next, reason: d.reason, n: s.routes.length + 1 }); s.live = d.next; if (d.next !== 'human_review' && s.nodes.human_review?.status === 'paused') s.nodes.human_review.status = 'completed'; break;
      case 'node_started': { const n = at(e.node); n.status = 'running'; n.runs++; break; }
      case 'node_completed': { const n = at(e.node); n.status = 'completed'; n.ms += d.duration_ms || 0; break; }
      case 'node_failed': { const n = at(e.node); n.status = 'failed'; n.ms += d.duration_ms || 0; n.error = d.error; break; }
      case 'node_retry': at(e.node).retries++; break;
      case 'tool_call': at(e.node).tools++; break;
      case 'llm_call': { const n = at(e.node); n.llm++; n.tokens += (d.prompt_tokens || 0) + (d.completion_tokens || 0); break; }
      case 'interrupt': { const n = at('human_review'); n.status = 'paused'; n.runs++; s.paused = true; break; }
      case 'review_action': at('human_review').status = 'completed'; s.paused = false; break;
      case 'workflow_completed': case 'workflow_failed': case 'workflow_cancelled': s.over = true; s.live = null; break;
    }
  }
  return s;
}
export interface Span { node: string; start: number; end: number; ms: number; status: NodeStatus; human?: boolean; index: number }
/** Spans on machine time. Waiting for a person is removed from the scale (it can last days) and reported separately. */
export function spans(events: RunEvent[]): { list: Span[]; total: number } {
  const t = (e: RunEvent) => new Date(e.ts).getTime(); if (!events.length) return { list: [], total: 1 };
  const t0 = t(events[0]); let gap = 0, pausedAt: number | null = null; const open: Record<string, { at: number; i: number }> = {}; const list: Span[] = []; let end = 1;
  events.forEach((e, i) => {
    if (pausedAt != null && (e.type === 'workflow_resumed' || e.type === 'review_action')) { const wait = t(e) - pausedAt; const h = list.find((x) => x.human && x.ms < 0); if (h) h.ms = wait; gap += wait; pausedAt = null; }
    const x = t(e) - t0 - gap; end = Math.max(end, x);
    if (e.type === 'interrupt') { pausedAt = t(e); list.push({ node: 'human_review', start: x, end: x, ms: -1, status: 'paused', human: true, index: i }); }
    else if (e.type === 'node_started') open[e.node] = { at: x, i };
    else if ((e.type === 'node_completed' || e.type === 'node_failed') && open[e.node]) { list.push({ node: e.node, start: open[e.node].at, end: x, ms: e.data.duration_ms ?? x - open[e.node].at, status: e.type === 'node_failed' ? 'failed' : 'completed', index: open[e.node].i }); delete open[e.node]; }
  });
  return { list: list.sort((a, b) => a.index - b.index), total: end };
}
export function say(e: RunEvent): string {
  const d = e.data ?? {}, q = (n: number, w: string) => `${n} ${w}${n === 1 ? '' : 's'}`;
  switch (e.type) {
    case 'workflow_started': return `Run started on ${d.mock ? 'the offline rules engine' : `${d.provider} (${d.model})`}`;
    case 'workflow_resumed': return 'Run resumed from its checkpoint'; case 'workflow_paused': return 'State saved. Waiting for a person.';
    case 'workflow_completed': return `Run finished${d.overall_risk_score != null ? ` with an overall risk of ${Number(d.overall_risk_score).toFixed(1)}` : ''}`; case 'workflow_failed': return d.error ? `Run failed: ${d.error}` : 'Run failed';
    case 'workflow_cancelled': return 'Cancelled. Finished steps are kept.'; case 'structured_output': return d.attempt > 1 ? 'The model’s second reply was still not usable' : 'The model’s reply was not in the agreed format, so it was asked again';
    case 'route': return `${LABEL[d.next] ?? d.next} is next: ${d.reason}`; case 'node_started': return d.attempt > 1 ? `Started, attempt ${d.attempt}` : 'Started';
    case 'node_completed': { const c = [['model_findings', 'passage'], ['llm_findings', 'passage'], ['risk_scores', 'score'], ['clauses', 'clause'], ['risks', 'risk rating'], ['missing', 'missing clause'], ['conflicts', 'conflict'], ['research', 'research note'], ['negotiation', 'negotiation draft'], ['pages', 'page']].find(([k]) => d[k] != null); return `Finished${c ? ` with ${q(d[c[0]], c[1])}` : ''}`; }
    case 'node_failed': return d.error || 'Failed'; case 'node_retry': return `Retrying${d.error ? ` after: ${d.error}` : ''}`;
    case 'tool_call': return `Used tool ${d.tool}${d.status === 'ok' ? '' : ` (${d.error || d.status})`}`; case 'llm_call': return `Asked the model: ${String(d.task).replace(/_/g, ' ')}, ${q((d.prompt_tokens || 0) + (d.completion_tokens || 0), 'token')}${d.token_source === 'estimated' ? ' (estimated)' : ''}`;
    case 'interrupt': return `Paused for a decision: ${(d.reasons || []).join('; ')}`; case 'review_action': return `Reviewer decided: ${Object.entries(d.summary || {}).filter(([, v]) => v).map(([k, v]) => `${v} ${k}`).join(', ') || d.action}`;
    default: return d.message ?? e.type.replace(/_/g, ' ');
  }
}
