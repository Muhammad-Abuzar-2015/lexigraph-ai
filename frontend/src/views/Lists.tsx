import { useQuery } from '@tanstack/react-query';
import { Link, useParams } from 'react-router-dom';
import { api } from '../api';
import { ArtDecision } from '../components/Art';
import { Icon, Loading, Menu, Problem, Sev } from '../components/ui';
import { useTitle } from '../hooks';
import { ago, bandOf, base, cap, clauseName, isDone, plural, score, when } from '../lib';
import type { Severity } from '../types';
import { ExportItems } from './Dashboard';

const Frame = ({ q, children }: { q: any; children: () => any }) => <div className="page">{q.isPending ? <Loading /> : q.error ? <Problem error={q.error} retry={() => q.refetch()} /> : children()}</div>;
export function Queue() {
  useTitle('Decisions'); const q = useQuery({ queryKey: ['queue'], queryFn: () => api.workflows('?status=awaiting_review'), refetchInterval: 5000 });
  return <Frame q={q}>{() => q.data!.length ? <><header className="head"><div><h1>Decisions</h1><p>These runs are paused at a saved checkpoint. Nothing goes into a report until you decide.</p></div></header>
    <table className="table hover"><thead><tr><th>Contract</th><th>Type</th><th>Paused</th><th><span className="sr">Open</span></th></tr></thead><tbody>{q.data!.map((w) => <tr key={w.id}><td><Link className="rowlink" to={`/w/${w.id}/review`}>{base(w.filename)}</Link></td><td>{w.contract_type ?? 'Not yet known'}</td><td className="soft">{ago(w.created_at)}</td><td className="num"><Link className="btn sm" to={`/w/${w.id}/review`}>Review findings</Link></td></tr>)}</tbody></table></>
    : <div className="empty" style={{ paddingTop: 48 }}><ArtDecision /><h2>No decisions waiting</h2><p className="soft">A run pauses here when evidence is weak, clauses contradict each other, a risk is critical, or the document tries to instruct the AI. You can make every run pause.</p><Link className="btn" to="/settings">Change when runs pause</Link></div>}</Frame>;
}
export function Reports() {
  useTitle('Reports'); const q = useQuery({ queryKey: ['reports'], queryFn: async () => ({ list: (await api.workflows('?limit=200')).filter((w) => isDone(w.status)), old: await api.legacyList().catch(() => []) }) });
  return <Frame q={q}>{() => <><header className="head"><div><h1>Reports</h1><p>Finished analyses, ready to export as PDF, Word or JSON.</p></div>{q.data!.list.length > 1 && <Link className="btn" to="/compare"><Icon n="compare" s={16} />Compare two versions</Link>}</header>
    {q.data!.list.length ? <div className="scroll-x"><table className="table hover" style={{ minWidth: 640 }}><thead><tr><th>Contract</th><th>Type</th><th>Overall risk</th><th>Finished</th><th><span className="sr">Export</span></th></tr></thead><tbody>{q.data!.list.map((w) => <tr key={w.id}><td><Link className="rowlink" to={`/w/${w.id}`}>{base(w.filename)}</Link>{w.mock && <div className="sm faint">Offline rules engine</div>}</td><td>{w.contract_type}</td><td>{w.risk_band && <Sev s={w.risk_band}>{score(w.overall_risk_score)} {cap(w.risk_band)}</Sev>}</td><td className="soft nowrap">{when(w.finished_at)}</td><td className="num"><Menu trigger={<button className="btn sm"><Icon n="down" s={15} />Export</button>}><ExportItems id={w.id} name={w.filename} /></Menu></td></tr>)}</tbody></table></div>
      : <div className="empty"><h2>No reports yet</h2><p className="soft">A report appears here when an analysis finishes.</p><Link className="btn" to="/dashboard">Go to contracts</Link></div>}
    {q.data!.old.length > 0 && <section className="sect"><div className="sect-h"><h2>Reports from version 1</h2></div><p className="soft sm" style={{ maxWidth: '70ch', marginBottom: 20 }}>Made before evidence was verified. A score of 0.0 usually means the old version failed without saying so, not that the contract was safe.</p><table className="table"><thead><tr><th>Contract</th><th>Risk</th><th>Uploaded</th></tr></thead><tbody>{q.data!.old.map((r: any) => <tr key={r.id}><td><Link className="rowlink" to={`/legacy/${r.id}`}>{base(r.filename)}</Link></td><td>{score(r.overall_risk_score)}</td><td className="soft">{when(r.upload_date)}</td></tr>)}</tbody></table></section>}</>}</Frame>;
}
export function Legacy() {
  const { id } = useParams(); const q = useQuery({ queryKey: ['legacy', id], queryFn: () => api.legacy(id!) }); const r = q.data; useTitle(r?.document_name ?? 'Version 1 report');
  return <Frame q={q}>{() => <><header className="head"><div><h1>{base(r.document_name)}</h1><p>{r.contract_type}, analysed by version 1</p></div><button className="btn" onClick={() => api.download(`/api/legacy-reports/${id}/download`, `legacy-${id}.docx`)}><Icon n="down" s={16} />Download Word</button></header>
    <div className="notice"><p>{r.notice}{!r.clauses.length && ' It contains no clauses, so the old version most likely failed. Analyse the contract again for a real result.'}</p></div>
    <section className="sect"><p className="soft" style={{ maxWidth: '72ch' }}>{r.executive_summary || 'No summary was stored.'}</p></section>
    {r.risks.length > 0 && <section className="sect"><div className="sect-h"><h2>{plural(r.risks.length, 'risk')}</h2><p>Overall {score(r.overall_risk_score)}</p></div>{[...r.risks].sort((a: any, b: any) => b.severity_score - a.severity_score).map((x: any, i: number) => <article key={i} className="mod stack"><div className="row between"><h3>{clauseName(x.clause_type)}</h3><Sev s={(x.severity as Severity) ?? bandOf(x.severity_score)}>{score(x.severity_score)}</Sev></div>{x.evidence.quote && <blockquote className="quote">{x.evidence.quote}</blockquote>}<p className="sm">{x.reasoning}</p></article>)}</section>}</>}</Frame>;
}
