import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useNavigate } from 'react-router-dom';
import { api } from '../api';
import { ArtDocuments } from '../components/Art';
import { Bars, Strip } from '../components/charts';
import { useUpload } from '../components/Upload';
import { Icon, Loading, Menu, MenuItem, MenuSep, Problem, Sev, StatusText, useFeedback } from '../components/ui';
import { usePortfolio, useTitle } from '../hooks';
import { SEVERITIES, ago, base, cap, isActive, isDone, ms, plural, score, stepName } from '../lib';
import type { PortfolioRow } from '../types';

export const linkFor = (w: { id: string; status: string }) => (w.status === 'awaiting_review' ? `/w/${w.id}/review` : `/w/${w.id}`);
export function useRemove() {
  const { confirm, toast } = useFeedback(), qc = useQueryClient();
  return async (w: { id: string; filename: string }) => { if (!(await confirm({ title: 'Delete this contract?', text: `${w.filename}, its report and its saved run will be permanently removed.`, action: 'Delete contract', danger: true }))) return false; try { await api.remove(w.id); toast('Contract deleted'); qc.invalidateQueries({ predicate: (q) => !q.queryKey.includes(w.id) }); return true; } catch (e) { toast((e as Error).message, true); return false; } };
}
const exports_ = [['PDF', '.pdf', 'pdf'], ['Word', '.docx', 'docx'], ['JSON', '', 'json']] as const;
export function ExportItems({ id, name }: { id: string; name: string }) {
  const { toast } = useFeedback();
  return <>{exports_.map(([t, ext, e]) => <MenuItem key={t} onSelect={() => { api.download(`/api/workflows/${id}/report${ext}`, `${base(name)}-review.${e}`).catch((x) => toast(x.message, true)); }}><Icon n="down" s={16} />Download {t}</MenuItem>)}</>;
}
export default function Dashboard() {
  useTitle('Contracts'); const nav = useNavigate(), upload = useUpload(), remove = useRemove(), { toast } = useFeedback();
  const q = usePortfolio(); const list = q.data ?? []; const key = list.map((w) => w.id + w.status).join();
  const agents = useQuery({ queryKey: ['agents', key], queryFn: api.agentStats, enabled: !!q.data }).data ?? [];
  const batches = useQuery({ queryKey: ['batches', key], queryFn: api.batches, enabled: !!q.data }).data ?? [];
  if (q.isPending) return <div className="page"><Loading /></div>; if (q.error) return <div className="page"><Problem error={q.error} retry={() => q.refetch()} /></div>;
  if (!list.length) return <div className="page"><div className="empty" style={{ paddingTop: 48 }}><ArtDocuments /><h2 style={{ fontSize: '2.75rem' }}>No contracts yet</h2><p className="soft">Choose a PDF to analyse. If you only want to look around, the project’s <span className="mono">samples</span> folder has three synthetic agreements, one with contradictions built in.</p><button className="btn primary lg" onClick={upload}><Icon n="plus" s={17} />Analyse a contract</button></div></div>;

  const waiting = list.filter((w) => w.status === 'awaiting_review'), active = list.filter((w) => isActive(w.status)), done = list.filter((w) => isDone(w.status));
  const found = done.flatMap((w) => w.findings); const avg = done.length ? done.reduce((a, w) => a + (w.overall_risk_score ?? 0), 0) / done.length : null;
  const title = waiting.length ? `${plural(waiting.length, 'contract')} ${waiting.length === 1 ? 'needs' : 'need'} your decision` : active.length ? `Analysing ${plural(active.length, 'contract')}` : 'Nothing is waiting on you';
  const log = list.flatMap((w) => [{ t: w.created_at, w, a: 'Uploaded' }, ...(w.finished_at && (isDone(w.status) || w.status === 'failed') ? [{ t: w.finished_at, w, a: w.status === 'failed' ? 'Stopped early' : 'Report ready for' }] : [])]).filter((x) => x.t).sort((a, b) => b.t!.localeCompare(a.t!)).slice(0, 7);
  const slow = Math.max(1, ...agents.map((a: any) => a.avg_ms ?? 0));
  return <div className="page">
    <header className="head"><h1>{title}</h1><div className="figures">{([[list.length, list.length === 1 ? 'contract' : 'contracts'], [active.length, 'running'], [done.length, 'complete'], [score(avg), 'average risk, out of 10']] as const).map(([v, l]) => <div className="fig" key={l}><b>{v}</b><span>{l}</span></div>)}</div></header>
    <div className="dash">
      <section className="sect" aria-labelledby="h-c"><div className="sect-h"><h2 id="h-c">Recent contracts</h2><p className="hide-sm">Each short mark is a finding. The tall one is the overall score.</p></div>
        <div className="scroll-x"><table className="table hover" style={{ minWidth: 700 }}><thead><tr><th>Contract</th><th style={{ width: '34%' }}><span className="strip-axis" aria-hidden><span>0</span><span>Severity</span><span>10</span></span></th><th>Overall</th><th>Uploaded</th><th><span className="sr">Actions</span></th></tr></thead>
          <tbody>{list.slice(0, 15).map((w: PortfolioRow) => <tr key={w.id}><td><Link className="rowlink" to={linkFor(w)}>{base(w.filename)}</Link><div className="sm faint">{isDone(w.status) ? [w.contract_type, w.page_count && plural(w.page_count, 'page'), w.conflicts && plural(w.conflicts, 'conflict')].filter(Boolean).join(', ') : <StatusText s={w.status} />}</div></td>
            <td>{isDone(w.status) ? <Strip findings={w.findings} total={w.overall_risk_score} /> : isActive(w.status) ? <><div className="progress"><i /></div><div className="xs faint" style={{ marginTop: 6 }}>{w.current_node ? stepName(w.current_node) : 'Starting'}</div></> : <span className="sm faint">{w.status === 'failed' ? 'No report' : 'Scored once you decide'}</span>}</td>
            <td>{w.risk_band ? <Sev s={w.risk_band}>{score(w.overall_risk_score)} {cap(w.risk_band)}</Sev> : <span className="faint">–</span>}</td><td className="nowrap soft">{ago(w.created_at)}</td>
            <td className="num"><Menu trigger={<button className="btn quiet icon sm" aria-label={`Actions for ${w.filename}`}><Icon n="more" /></button>}><MenuItem onSelect={() => nav(linkFor(w))}><Icon n="doc" s={16} />Open</MenuItem><MenuItem onSelect={() => nav(`/w/${w.id}/observatory`)}><Icon n="graph" s={16} />See how it was analysed</MenuItem>{isDone(w.status) && <><MenuItem onSelect={() => nav(`/w/${w.id}/risk`)}><Icon n="sliders" s={16} />Risk in detail</MenuItem><MenuSep /><ExportItems id={w.id} name={w.filename} /></>}<MenuSep /><MenuItem danger onSelect={() => { remove(w); }}><Icon n="trash" s={16} />Delete</MenuItem></Menu></td></tr>)}</tbody></table></div></section>
      <aside><div className="queue"><h2>{waiting.length ? 'Waiting for you' : 'All decided'}</h2><p>{waiting.length ? 'These runs are paused at a saved checkpoint. They continue when you decide.' : 'Runs pause here when evidence is weak, clauses contradict or a risk is critical.'}</p><ul>{waiting.slice(0, 5).map((w) => <li key={w.id}><Link to={`/w/${w.id}/review`}><span><b>{base(w.filename)}</b><span>Paused {ago(w.created_at).toLowerCase()}</span></span><Icon n="right" s={18} /></Link></li>)}</ul></div></aside>
    </div>
    <div className="trio sect">
      <section aria-labelledby="h-r"><div className="sect-h"><h2 id="h-r">Findings by severity</h2><p>{plural(found.length, 'finding')}</p></div>{found.length ? <Bars rows={SEVERITIES.slice(0, 4).map((s) => ({ label: cap(s), value: found.filter((f) => f.severity === s).length, color: `var(--${s})` }))} /> : <p className="sm soft">Appears when the first report is complete.</p>}</section>
      <section aria-labelledby="h-a"><div className="sect-h"><h2 id="h-a">Agent performance</h2><p>Average time</p></div>{agents.length ? <div className="bars">{agents.filter((a: any) => a.avg_ms != null).sort((a: any, b: any) => b.avg_ms - a.avg_ms).slice(0, 8).map((a: any) => <div className="bar" key={a.node} style={{ gridTemplateColumns: '136px 1fr 54px' }}><span className="trunc">{stepName(a.node)}</span><span className="track"><i style={{ width: `${Math.max(1, (a.avg_ms / slow) * 100)}%`, background: a.failures ? 'var(--high)' : 'var(--ink-2)' }} /></span><span className="n nowrap">{ms(a.avg_ms)}</span></div>)}<p className="hint">{plural(agents.reduce((n: number, a: any) => n + a.runs, 0), 'step')} run, {plural(agents.reduce((n: number, a: any) => n + a.retries, 0), 'retry', 'retries')}, {plural(agents.reduce((n: number, a: any) => n + a.failures, 0), 'failure')}</p></div> : <p className="sm soft">Appears after the first run.</p>}</section>
      <section aria-labelledby="h-l"><div className="sect-h"><h2 id="h-l">Recent activity</h2></div><ol className="log">{log.map((x, i) => <li key={i}><time>{ago(x.t)}</time><span className="trunc">{x.a} <Link to={linkFor(x.w)}>{base(x.w.filename)}</Link></span></li>)}</ol></section>
    </div>
    {batches.length > 0 && <section className="sect"><div className="sect-h"><h2>Batches</h2></div><table className="table"><thead><tr><th>Batch</th><th>Contracts</th><th>Progress</th><th>Created</th><th><span className="sr">Retry</span></th></tr></thead><tbody>{batches.map((b: any) => <tr key={b.id}><td style={{ fontWeight: 500 }}>{b.name}</td><td>{b.workflows.map((w: any, i: number) => <span key={w.id}>{i > 0 && ', '}<Link to={linkFor(w)}>{base(w.filename)}</Link></span>)}</td><td>{Object.entries(b.by_status).map(([k, v]) => `${v} ${k.replace(/_/g, ' ').replace('completed with warnings', 'complete, with notes')}`).join(', ')}</td><td className="soft">{ago(b.created_at)}</td><td className="num">{((b.by_status.failed ?? 0) + (b.by_status.cancelled ?? 0)) > 0 && <button className="btn sm" onClick={() => api.retryBatch(b.id).then((x) => { toast(`Continuing ${plural(x.retried.length, 'contract')}`); q.refetch(); }).catch((e) => toast(e.message, true))}>Retry unfinished</button>}</td></tr>)}</tbody></table></section>}
  </div>;
}
