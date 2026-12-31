import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useMemo, useState } from 'react';
import { Navigate, useNavigate, useParams } from 'react-router-dom';
import { ApiError, api } from '../api';
import { Conf, Expand, Loading, Problem, Select, Sev, useFeedback } from '../components/ui';
import { useTitle, useWorkflow } from '../hooks';
import { base, bandOf, cap, clauseName, plural, score, tidy } from '../lib';
import type { Clause, PendingReview, Risk } from '../types';
import { WsBar } from './Workspace';

type Choice = { action: 'approve' | 'reject' | 'edit'; type?: string };
export default function Review() {
  const { id } = useParams() as { id: string }; const w = useWorkflow(id), q = useQuery({ queryKey: ['review', id], queryFn: () => api.review(id), retry: false, gcTime: 0 }), types = useQuery({ queryKey: ['types'], queryFn: api.clauseTypes, staleTime: Infinity }); useTitle('Review findings');
  if (q.error instanceof ApiError && q.error.status === 409) return <Navigate to={`/w/${id}`} replace />; if (q.error || w.error) return <div className="page"><Problem error={q.error ?? w.error} /></div>; if (!q.data || !w.data) return <div className="page"><Loading /></div>;
  return <><WsBar wf={w.data} at="review" /><Form id={id} name={w.data.filename} data={q.data} types={(types.data ?? []).map((t: any) => t.name)} /></>;
}
function Form({ id, name, data, types }: { id: string; name: string; data: PendingReview; types: string[] }) {
  const nav = useNavigate(), qc = useQueryClient(), { confirm, toast } = useFeedback(); const [c, setC] = useState<Record<string, Choice>>({}); const [scores, setScores] = useState<Record<string, string>>({}); const [busy, setBusy] = useState(false);
  const byClause = useMemo(() => { const m: Record<string, Risk[]> = {}; data.risks.forEach((r) => (m[r.clause_id] ??= []).push(r)); return m; }, [data]);
  const flagged = new Set([...(data.request?.flagged_clause_ids ?? []), ...data.conflicts.flatMap((x) => x.clause_ids)]); const top = (x: Clause) => Math.max(0, ...(byClause[x.id] ?? []).map((r) => r.severity_score));
  const list = useMemo(() => [...data.clauses].sort((a, b) => +flagged.has(b.id) - +flagged.has(a.id) || +b.uncertain - +a.uncertain || top(b) - top(a)), [data]); // eslint-disable-line
  const all = types.length ? types : [...new Set([...data.clauses.flatMap((x) => x.clause_types)])]; const made = Object.keys(c).length, left = list.length - made;
  const bad = Object.values(scores).some((v) => v !== '' && !(+v >= 0 && +v <= 10));
  const send = async (rest: boolean, again = false) => {
    if (bad) return toast('Severity must be between 0 and 10.', true);
    if (again && !(await confirm({ title: 'Analyse the contract again?', text: 'The run goes back over the pages and pauses here once more. Decisions you made on this page are not kept.', action: 'Analyse again' }))) return;
    if (!again && !rest && left && !(await confirm({ title: `${plural(left, 'finding')} left undecided`, text: 'They will go into the report as they are, marked as not reviewed.', action: 'Submit anyway' }))) return;
    setBusy(true);
    try {
      const risks = Object.fromEntries(Object.entries(scores).filter(([k, v]) => v !== '' && c[k]?.action !== 'reject').map(([k, v]) => [k, { action: 'override', severity_score: +v, note: 'Set in review' }]));
      await api.submitReview(id, { reviewer: 'reviewer', submit_action: again ? 'reanalyze' : 'submit', approve_all_remaining: rest, risks, clauses: Object.fromEntries(Object.entries(c).map(([k, v]) => [k, v.action === 'edit' ? { action: 'edit', clause_types: [v.type] } : { action: v.action }])), reanalyze_pages: again ? [...new Set(data.clauses.map((x) => x.evidence.page))] : [] });
      toast(again ? 'Analysing again' : 'Decisions submitted. Writing the report.'); await qc.invalidateQueries({ predicate: (q) => ['portfolio', 'wf', 'queue'].includes(String(q.queryKey[0])) }); nav(`/w/${id}`);
    } catch (e) { toast((e as Error).message, true); setBusy(false); }
  };
  return <div className="page"><header className="head"><div><h1>Check {base(name)} before the report</h1><p>Your decisions change what the report says. They are also saved as an evaluation set, and never used to retrain a model automatically.</p></div></header>
    <div className="notice"><h2 style={{ fontSize: 'var(--t-3)', marginBottom: 4 }}>Why this run paused</h2><ul>{(data.request?.reasons ?? ['Reviewer approval requested']).map((r) => <li key={r}>{cap(r)}</li>)}{data.verification?.issues?.map((i) => <li key={i.id} className="soft sm">{i.message}</li>)}</ul></div>
    {data.conflicts.length > 0 && <section className="sect"><div className="sect-h"><h2>Contradictions</h2><p>These stay in the report so you can settle them with the other side</p></div>{data.conflicts.map((x) => <article key={x.id} className="mod"><div className="row between" style={{ marginBottom: 14 }}><h3>{x.explanation}</h3><Sev s={x.severity} /></div><div className="versus">{x.passages?.map((p, i) => <div key={i}><blockquote className="quote">{p.quote}</blockquote><p className="sm faint" style={{ marginTop: 6 }}>Page {p.page}</p></div>)}</div></article>)}</section>}
    <section className="sect"><div className="sect-h"><h2>{plural(list.length, 'finding')}</h2><p>Flagged and highest-risk first</p></div>{list.map((x) => { const ch = c[x.id], rs = byClause[x.id] ?? []; const set = (v: Choice | null) => setC((p) => { const n = { ...p }; if (v) n[x.id] = v; else delete n[x.id]; return n; }); const v = scores[x.id] ?? '';
      return <article key={x.id} className={`decide ${ch ? 'done' : ''}`}><div className="stack"><div className="row wrap" style={{ gap: '4px 14px' }}><h3 style={ch?.action === 'reject' ? { textDecoration: 'line-through', color: 'var(--ink-3)' } : undefined}>{ch?.action === 'edit' && ch.type ? clauseName(ch.type) : x.clause_types.map(clauseName).join(', ')}</h3>{flagged.has(x.id) && <span className="tag mark">Flagged</span>}{x.uncertain && <span className="tag mark">Low confidence</span>}</div><blockquote className="quote">{x.evidence.quote}</blockquote><div className="row wrap sm soft" style={{ gap: '4px 16px' }}><span>Page {x.evidence.page}</span><Conf v={x.confidence} /></div>{rs.map((r) => <p key={r.clause_type} className="sm"><Sev s={r.severity}>{score(r.severity_score)}</Sev>  {tidy(r.reasoning, r.clause_type)}</p>)}</div>
        <div className="stack" style={{ alignContent: 'start' }}><div className="segmented" role="group" aria-label={`Decision for ${clauseName(x.clause_types[0])}`}>{(['approve', 'edit', 'reject'] as const).map((a) => <button key={a} aria-pressed={ch?.action === a} onClick={() => set(ch?.action === a ? null : a === 'edit' ? { action: 'edit', type: x.clause_types[0] } : { action: a })}>{{ approve: 'Approve', edit: 'Correct', reject: 'Reject' }[a]}</button>)}</div>
          <Expand open={ch?.action === 'edit'}><div className="stack" style={{ padding: 2 }}><div className="field"><span className="label">Clause type</span><Select label="Clause type" value={ch?.type ?? x.clause_types[0]} onChange={(t) => set({ action: 'edit', type: t })} options={[...new Set([...x.clause_types, ...all])].map((t) => [t, clauseName(t)])} /></div>{rs.length > 0 && <div className="field"><label htmlFor={`s-${x.id}`}>Severity, 0 to 10</label><input id={`s-${x.id}`} className="input" inputMode="decimal" placeholder={score(rs[0].severity_score)} value={v} aria-invalid={v !== '' && !(+v >= 0 && +v <= 10)} onChange={(e) => setScores((s) => ({ ...s, [x.id]: e.target.value.replace(',', '.') }))} /><span className="hint">{v !== '' && +v >= 0 && +v <= 10 ? `${cap(bandOf(+v))} risk` : v !== '' ? 'Enter a number from 0 to 10' : 'Leave blank to keep the rubric’s score'}</span></div>}</div></Expand></div></article>; })}</section>
    <div className="dock"><p>{made ? `${plural(made, 'decision')} made, ${left} left` : 'No decisions made yet'}</p><div className="row wrap"><button className="btn" disabled={busy} onClick={() => send(false, true)}>Analyse again</button><button className="btn" disabled={busy || !made} onClick={() => send(false)}>Submit these decisions</button><button className="btn primary" disabled={busy} onClick={() => send(true)}>{made ? 'Approve the rest and submit' : 'Approve everything'}</button></div></div></div>;
}
