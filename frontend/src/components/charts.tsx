import { motion } from 'motion/react';
import { BANDS, SEVERITIES, cap, clauseName, inText, score } from '../lib';
import type { Risk, Severity } from '../types';
import { OUT, Tip } from './ui';

/** One contract on the 0–10 scale. Short ticks are findings, the tall ink mark is the overall score. */
export function Strip({ findings, total }: { findings: { score: number; severity: Severity; type: string }[]; total: number | null }) {
  const x = (v: number) => `${v * 10}%`; const n = new Map<number, number>();
  return <svg className="strip" role="img" aria-label={`${findings.length} findings, overall risk ${score(total)} of 10`}><line className="zone" x1="0" x2="100%" y1="29" y2="29" />{BANDS.slice(1).map((b) => <line key={b.key} className="zone" x1={x(b.from)} x2={x(b.from)} y1="24" y2="29" />)}
    {findings.map((f, i) => { const k = n.get(f.score) ?? 0; n.set(f.score, k + 1); return <line key={i} className="tick" x1={x(f.score)} x2={x(f.score)} y1={22 - k * 5} y2={26 - k * 5} stroke={`var(--${f.severity})`} strokeWidth={5} style={{ strokeWidth: 5 }}><title>{`${clauseName(f.type)} ${f.score.toFixed(1)}`}</title></line>; })}
    {total != null && <line className="all" x1={x(total)} x2={x(total)} y1="1" y2="29" />}</svg>;
}
export const Bars = ({ rows, max }: { rows: { label: string; value: number; color: string }[]; max?: number }) => { const m = max ?? Math.max(1, ...rows.map((r) => r.value)); return <div className="bars">{rows.map((r) => <div className="bar" key={r.label}><span>{r.label}</span><span className="track"><motion.i initial={{ scaleX: 0 }} animate={{ scaleX: 1 }} transition={{ duration: 0.42, ease: OUT }} style={{ width: `${(r.value / m) * 100}%`, background: r.color }} /></span><span className="n">{r.value}</span></div>)}</div>; };

const COLS: [string, number, number][] = [['Below 60%', 0, 0.6], ['60 to 74%', 0.6, 0.75], ['75 to 89%', 0.75, 0.9], ['90% or more', 0.9, 1.01]];
export function Matrix({ risks, onPick }: { risks: Risk[]; onPick: (r: Risk) => void }) {
  return <div className="matrix"><span />{COLS.map(([l]) => <span key={l} className="ax c">{l}</span>)}{SEVERITIES.slice(0, 4).map((s) => <Row key={s} s={s} />)}</div>;
  function Row({ s }: { s: Severity }) { return <><span className="ax">{cap(s)}</span>{COLS.map(([l, a, b]) => <div className="cell" key={l}>{risks.filter((r) => r.severity === s && r.confidence >= a && r.confidence < b).sort((p, q) => q.severity_score - p.severity_score).map((r) => <Tip key={r.clause_id + r.clause_type} text={`${clauseName(r.clause_type)}, page ${r.evidence.page}`}><button className={`chip sev-${s}`} onClick={() => onPick(r)} aria-label={`${clauseName(r.clause_type)}, severity ${score(r.severity_score)}`}>{score(r.severity_score)}</button></Tip>)}</div>)}</>; }
}
/** The arithmetic behind one score, straight from the rubric's recorded factors. */
export function Sum({ r }: { r: Risk }) {
  const prot = r.factors.find((f) => f.name === 'protective_clause'); const start = prot ? r.base_score - prot.delta : r.base_score;
  const raw = r.base_score + r.factors.filter((f) => f !== prot).reduce((a, f) => a + f.delta, 0);
  return <div className="sum"><div><span>Starting point for this clause type</span><span className="n">{start.toFixed(1)}</span></div>{r.factors.map((f) => <div key={f.name}><span>{cap(f.detail)}</span><span className="n">{f.delta > 0 ? '+' : '−'}{Math.abs(f.delta).toFixed(1)}</span></div>)}{!r.reviewer_override && Math.abs(raw - r.severity_score) > 0.05 && <div><span>Held to the scale’s limits (0.5 to 10)</span><span className="n">{(r.severity_score - raw > 0 ? '+' : '−') + Math.abs(r.severity_score - raw).toFixed(1)}</span></div>}{r.reviewer_override && <div><span>Set by a reviewer (was {score(r.reviewer_override.original_score)})</span><span className="n">{score(r.severity_score)}</span></div>}<div><span>Severity</span><span className="n">{score(r.severity_score)}</span></div></div>;
}

const CH: [string, string][] = [['remote', 'Unusual event'], ['possible', 'If a party acts'], ['likely', 'Automatic or ongoing']];
/** Severity against how readily the clause is triggered. Clauses whose wording does not say are listed under the grid. */
export function LikelihoodMatrix({ risks, onPick }: { risks: Risk[]; onPick: (r: Risk) => void }) {
  const none = risks.filter((r) => !r.likelihood);
  return <><div className="matrix three"><span />{CH.map(([k, l]) => <span key={k} className="ax c">{l}</span>)}{SEVERITIES.slice(0, 4).map((s) => [<span key={s} className="ax">{cap(s)}</span>, ...CH.map(([k]) => <div className="cell" key={s + k}>{risks.filter((r) => r.severity === s && r.likelihood === k).map((r) => <Tip key={r.clause_id + r.clause_type} text={`${clauseName(r.clause_type)}, page ${r.evidence.page}. It ${r.likelihood_basis}.`}><button className={`chip sev-${s}`} onClick={() => onPick(r)} aria-label={`${clauseName(r.clause_type)}, severity ${score(r.severity_score)}`}>{score(r.severity_score)}</button></Tip>)}</div>)])}</div>{none.length > 0 && <p className="hint" style={{ marginTop: 12 }}>The wording does not say for {none.map((r) => inText(r.clause_type)).join(', ')}.</p>}</>;
}
