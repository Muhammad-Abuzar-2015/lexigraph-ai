import type { Severity, Status } from './types';

export const SEVERITIES: Severity[] = ['critical', 'high', 'medium', 'low', 'informational'];
export const BANDS: { key: Severity; from: number; to: number; label: string }[] = [
  { key: 'low', from: 0, to: 4, label: 'Low' }, { key: 'medium', from: 4, to: 6.5, label: 'Medium' }, { key: 'high', from: 6.5, to: 8.5, label: 'High' }, { key: 'critical', from: 8.5, to: 10, label: 'Critical' }];
export const bandOf = (s: number): Severity => (s < 4 ? 'low' : s < 6.5 ? 'medium' : s < 8.5 ? 'high' : 'critical');
export const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
export const plural = (n: number, one: string, many = one + 's') => `${n} ${n === 1 ? one : many}`;
export const isActive = (s: Status) => s === 'queued' || s === 'running';
export const isDone = (s: Status) => s === 'completed' || s === 'completed_with_warnings';
export const score = (n: number | null | undefined) => (n == null ? '–' : n.toFixed(1));
export const pct = (n: number) => `${Math.round(n * 100)}%`;
export const ms = (n: number) => (n < 1 ? '<1 ms' : n < 1000 ? `${Math.round(n)} ms` : n < 60000 ? `${(n / 1000).toFixed(1)} s` : `${Math.floor(n / 60000)} min ${Math.round((n % 60000) / 1000)} s`);
const utc = (iso: string) => new Date(/[zZ]|[+-]\d\d:\d\d$/.test(iso) ? iso : iso + 'Z');
export const when = (iso: string | null) => (iso ? utc(iso).toLocaleString(undefined, { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' }) : '–');
export const ago = (iso: string | null) => {
  if (!iso) return '–'; const s = (Date.now() - utc(iso).getTime()) / 1000;
  if (s < 60) return 'Just now'; if (s < 3600) return `${Math.floor(s / 60)} min ago`; if (s < 86400) return `${Math.floor(s / 3600)} h ago`; if (s < 86400 * 7) return `${Math.floor(s / 86400)} d ago`;
  return utc(iso).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' });
};
export const base = (f: string) => f.replace(/\.pdf$/i, '');

// CUAD stores title-cased labels. Show them the way a lawyer would write them.
const NAMES: Record<string, string> = { 'Ip Ownership Assignment': 'IP ownership assignment', 'Joint Ip Ownership': 'Joint IP ownership', 'Rofr/Rofo/Rofn': 'Right of first refusal or offer', 'Uncapped Liability': 'Uncapped liability', 'Unlimited/All-You-Can-Eat-License': 'Unlimited-use license', 'Affiliate License-Licensor': 'Affiliate license (licensor)', 'Affiliate License-Licensee': 'Affiliate license (licensee)', 'Revenue/Profit Sharing': 'Revenue or profit sharing', 'Non-Compete': 'Non-compete' };
export const clauseName = (t: string) => NAMES[t] ?? cap(t.toLowerCase());
/** Backend sentences embed the raw label; swap it for the display name. */
export const tidy = (text: string, type: string) => text.split(type).join(clauseName(type)).replace(/^./, (c) => c.toUpperCase());

export const STEP: Record<string, string> = { ingest: 'Reading', document_intelligence: 'Read the text', security_scan: 'Security scan', extraction: 'Clause extraction', cuad_model: 'CUAD model', language_model: 'Language model', classification: 'Reconcile', analysis: 'Analysis', risk_scoring: 'Risk scoring', risk: 'Risk reasoning', missing: 'Missing clauses', conflicts: 'Contradictions', protections: 'Protections', retrieval: 'Source search', research: 'Research notes', verify: 'Verification', evidence_check: 'Evidence check', verification: 'Claims check', human_review: 'Your review', negotiation: 'Negotiation', reporting: 'Report', report: 'Write report', quality_assurance: 'Quality check', fail: 'Failure handler', supervisor: 'Supervisor', runner: 'Runner' };
export const stepName = (n: string) => STEP[n.split(':').pop() ?? n] ?? n.replace(/_/g, ' ');

/** Same formula as agents/risk_rubric.py: overall_risk(). */
export const overall = (scores: number[], adder: number) => {
  if (!scores.length) return { total: Math.min(10, adder), worst: 0, mean: 0 };
  const top = [...scores].sort((a, b) => b - a).slice(0, 5); const mean = top.reduce((a, b) => a + b, 0) / top.length;
  return { total: Math.min(10, 0.5 * top[0] + 0.5 * mean + adder), worst: top[0], mean };
};

/** For use inside a sentence: "IP ownership assignment" keeps its capitals, "Insurance" does not. */
export const inText = (t: string) => clauseName(t).replace(/^[A-Z](?![A-Z])/, (c) => c.toLowerCase());
