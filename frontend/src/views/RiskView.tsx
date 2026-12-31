import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { api } from '../api';
import { Bars, LikelihoodMatrix, Matrix, Sum } from '../components/charts';
import { Conf, Expand, Loading, Problem, Sev } from '../components/ui';
import { useTitle, useWorkflow } from '../hooks';
import { SEVERITIES, base, cap, clauseName, overall, plural, score, tidy } from '../lib';
import type { Report, Risk } from '../types';
import { WsBar } from './Workspace';

export function Equation({ risks, adder, total }: { risks: number[]; adder: number; total: number }) {
  const o = overall(risks, adder);
  return <div className="equation"><div className="t total"><b>{score(total)}</b><span>Overall</span></div><span className="op">=</span><div className="t"><b>½ × {score(o.worst)}</b><span>worst clause</span></div><span className="op">+</span><div className="t"><b>½ × {o.mean.toFixed(2)}</b><span>average of the top {Math.min(5, risks.length)}</span></div><span className="op">+</span><div className="t"><b>{adder.toFixed(1)}</b><span>missing protections</span></div></div>;
}
export default function RiskView() {
  const { id } = useParams() as { id: string }; const w = useWorkflow(id), q = useQuery({ queryKey: ['report', id], queryFn: () => api.report(id), staleTime: Infinity }); useTitle(w.data ? `Risk in ${base(w.data.filename)}` : 'Risk');
  if (w.error || q.error) return <div className="page"><Problem error={w.error ?? q.error} /></div>; if (!w.data || !q.data) return <div className="page"><Loading /></div>;
  return <><WsBar wf={w.data} at="risk" /><Body id={id} rep={q.data} /></>;
}
function Body({ id, rep }: { id: string; rep: Report }) {
  const nav = useNavigate(); const [open, setOpen] = useState<string | null>(null); const risks = [...rep.risks].sort((a, b) => b.severity_score - a.severity_score || b.confidence - a.confidence);
  const go = (r: { clause_id: string; clause_type: string }) => nav(`/w/${id}?clause=${r.clause_id}&type=${encodeURIComponent(r.clause_type)}`); const k = (r: Risk) => r.clause_id + r.clause_type;
  const order = { must_have: 0, important: 1 } as Record<string, number>; const nego = [...rep.negotiation].sort((a, b) => (order[a.priority] ?? 2) - (order[b.priority] ?? 2));
  return <div className="page">
    {risks.length ? <Equation risks={risks.map((r) => r.severity_score)} adder={rep.overall_risk_missing_adder} total={rep.overall_risk_score} /> : <p className="soft">No clause in this contract is rated for risk.</p>}
    <div className="two sect"><section><div className="sect-h"><h2>Severity against confidence</h2><p>Select a score to see its clause</p></div><Matrix risks={risks} onPick={go} /></section>
      <section><div className="sect-h"><h2>Findings by severity</h2><p>{plural(risks.length, 'finding')}</p></div><Bars rows={SEVERITIES.slice(0, 4).map((s) => ({ label: cap(s), value: rep.risk_distribution[s] ?? 0, color: `var(--${s})` }))} /><p className="hint" style={{ marginTop: 18 }}>Severity comes from a fixed rubric, so the same words always get the same score. Confidence is separate: it says how sure the system is that it read the clause correctly.</p></section></div>
    {risks.some((r) => r.likelihood) && <section className="sect"><div className="sect-h"><h2>Severity against how easily it is triggered</h2></div><div style={{ maxWidth: 760 }}><LikelihoodMatrix risks={risks} onPick={go} /></div></section>}
    <section className="sect"><div className="sect-h"><h2>Every rated clause</h2><p>Select a clause for its arithmetic</p></div><div className="scroll-x"><table className="table hover" style={{ minWidth: 720 }}><thead><tr><th>Clause</th><th>Evidence</th><th>Confidence</th><th>Severity</th></tr></thead><tbody>{risks.map((r) => <tr key={k(r)} style={{ verticalAlign: 'top' }}><td style={{ width: 250, verticalAlign: 'top' }}><button className="disclose" style={{ color: 'var(--ink)', fontWeight: 500, fontSize: 'var(--t-3)', textAlign: 'left' }} aria-expanded={open === k(r)} onClick={() => setOpen(open === k(r) ? null : k(r))}>{clauseName(r.clause_type)}</button></td><td style={{ verticalAlign: 'top' }}><p className="contract" style={{ fontSize: '.95rem', maxWidth: '62ch' }}>{r.evidence.quote}</p><Expand open={open === k(r)}><div className="stack" style={{ maxWidth: 460, padding: '16px 0 6px' }}><Sum r={r} /><p>{tidy(r.recommended_action, r.clause_type)}</p></div></Expand><Link className="sm" to={`/w/${id}?clause=${r.clause_id}&type=${encodeURIComponent(r.clause_type)}`}>Page {r.evidence.page}</Link></td><td style={{ verticalAlign: 'top' }}><Conf v={r.confidence} /></td><td style={{ verticalAlign: 'top' }}><Sev s={r.severity}>{score(r.severity_score)} {cap(r.severity)}</Sev></td></tr>)}</tbody></table></div></section>
    <div className="two sect"><section><div className="sect-h"><h2>What to negotiate first</h2></div>{nego.length ? <ol>{nego.map((n, i) => <li key={i} className="mod" style={{ padding: '14px 0' }}><div className="row between"><Link to={`/w/${id}?tab=negotiate&clause=${n.clause_id}&type=${encodeURIComponent(n.clause_type)}`} style={{ fontWeight: 500 }}>{clauseName(n.clause_type)}</Link><span className="sm soft">{n.priority === 'must_have' ? 'Must have' : n.priority === 'important' ? 'Important' : 'Nice to have'}</span></div></li>)}</ol> : <p className="soft sm">No negotiation drafts were made.</p>}</section>
      <section><div className="sect-h"><h2>Gaps and contradictions</h2></div>{!rep.conflicts.length && !rep.missing_clauses.length && <p className="soft sm">None found.</p>}{rep.conflicts.map((x) => <div key={x.id} className="mod stack" style={{ padding: '14px 0', gap: 4 }}><div className="row between"><Link to={`/w/${id}?tab=gaps`} style={{ fontWeight: 500 }}>{x.category}</Link><Sev s={x.severity} /></div><p className="sm soft">{x.explanation}</p></div>)}{rep.missing_clauses.map((m) => <div key={m.clause_type} className="mod row between" style={{ padding: '14px 0' }}><Link to={`/w/${id}?tab=gaps`} style={{ fontWeight: 500 }}>{clauseName(m.clause_type)}</Link><span className="sm soft">Not found</span></div>)}</section></div>
    <p className="hint sect">{rep.disclaimer} <Link to="/compare">Compare this contract with another version</Link></p></div>;
}
