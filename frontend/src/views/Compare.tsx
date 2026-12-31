import { useQuery } from '@tanstack/react-query';
import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../api';
import { Loading, Problem, Select, Sev } from '../components/ui';
import { useTitle } from '../hooks';
import { bandOf, base, cap, clauseName, isDone, plural, score, when } from '../lib';

/** Word-level diff (longest common subsequence) so only the changed words are marked. */
function diff(a: string, b: string) {
  const x = a.split(/\s+/), y = b.split(/\s+/); const t = Array.from({ length: x.length + 1 }, () => new Uint16Array(y.length + 1));
  for (let i = x.length - 1; i >= 0; i--) for (let j = y.length - 1; j >= 0; j--) t[i][j] = x[i] === y[j] ? t[i + 1][j + 1] + 1 : Math.max(t[i + 1][j], t[i][j + 1]);
  const l: [string, boolean][] = [], r: [string, boolean][] = []; let i = 0, j = 0;
  while (i < x.length || j < y.length) { if (i < x.length && j < y.length && x[i] === y[j]) { l.push([x[i++], false]); r.push([y[j++], false]); } else if (j >= y.length || (i < x.length && t[i + 1][j] >= t[i][j + 1])) l.push([x[i++], true]); else r.push([y[j++], true]); }
  const runs = (s: [string, boolean][]) => s.reduce<[string, boolean][]>((o, [w, c]) => { const p = o[o.length - 1]; if (p && p[1] === c) p[0] += ' ' + w; else o.push([w, c]); return o; }, []);
  return [runs(l), runs(r)] as const;
}
function Slope({ rows }: { rows: { clause_type: string; before: number; after: number }[] }) {
  const H = 260, y = (v: number) => 14 + (1 - v / 10) * (H - 28); const near = (k: 'before' | 'after') => { const s = rows.map((r) => ({ r, y: y(r[k]) })).sort((a, b) => a.y - b.y); s.forEach((p, i) => { if (i && p.y - s[i - 1].y < 17) p.y = s[i - 1].y + 17; }); return new Map(s.map((p) => [p.r.clause_type, p.y])); }; const L = near('before'), R = near('after');
  return <svg viewBox={`0 0 640 ${H + 20}`} style={{ width: '100%', maxWidth: 720 }} role="img" aria-label={rows.map((r) => `${clauseName(r.clause_type)} from ${r.before} to ${r.after}`).join('; ')}>{[200, 440].map((x) => <line key={x} x1={x} x2={x} y1="8" y2={H} stroke="var(--line-2)" />)}{rows.map((r) => { const c = r.after > r.before ? 'var(--high)' : 'var(--green)'; return <g key={r.clause_type}><line x1="200" x2="440" y1={y(r.before)} y2={y(r.after)} stroke={c} strokeWidth="1.75" /><circle cx="200" cy={y(r.before)} r="3.5" fill={c} /><circle cx="440" cy={y(r.after)} r="3.5" fill={c} /><text x="188" y={L.get(r.clause_type)! + 4} textAnchor="end" fontSize="12.5" fill="var(--ink)">{clauseName(r.clause_type)} {score(r.before)}</text><text x="452" y={R.get(r.clause_type)! + 4} fontSize="12.5" fill="var(--ink)">{score(r.after)} {clauseName(r.clause_type)}</text></g>; })}</svg>;
}
export default function Compare() {
  useTitle('Compare'); const q = useQuery({ queryKey: ['done'], queryFn: async () => (await api.workflows('?limit=200')).filter((w) => isDone(w.status)) }); const list = q.data ?? []; const [a, setA] = useState(''), [b, setB] = useState('');
  const c = useQuery({ queryKey: ['cmp', a, b], queryFn: () => api.compare(a, b), enabled: !!a && !!b && a !== b });
  const opts = list.map((w) => [w.id, `${base(w.filename)}, ${when(w.finished_at)}`] as [string, string]);
  if (q.isPending) return <div className="page"><Loading /></div>; if (q.error) return <div className="page"><Problem error={q.error} /></div>;
  if (list.length < 2) return <div className="page"><div className="empty" style={{ paddingTop: 72 }}><h2>Compare needs two finished contracts</h2><p className="soft">Analyse the original and the revised version, then come back to see what changed and how the risk moved.</p><Link className="btn" to="/dashboard">Go to contracts</Link></div></div>;
  return <div className="page"><header className="head"><div><h1>Compare versions</h1><p>See which clauses a revision added, removed or reworded, and how the risk moved.</p></div></header>
    <div className="pick"><div className="field"><span className="label">Original</span><Select label="Original" placeholder="Choose a contract" value={a} onChange={setA} options={opts} /></div><div className="field"><span className="label">Revised</span><Select label="Revised" placeholder="Choose a contract" value={b} onChange={setB} options={opts} /></div><button className="btn" disabled={!a || !b} style={{ minHeight: 38 }} onClick={() => { setA(b); setB(a); }}>Swap</button></div>
    {a && a === b && <p className="sect soft">These are the same analysis. Choose two different ones.</p>}{c.isFetching && <div className="sect"><Loading h={200} /></div>}{c.error && <Problem error={c.error} />}{c.data && !c.isFetching && a !== b && <Result c={c.data} a={a} b={b} />}</div>;
}
function Result({ c, a, b }: { c: any; a: string; b: string }) {
  const moved = [...c.increased_risk, ...c.reduced_risk]; const d = c.overall_risk_delta;
  const List = ({ t, items, id }: { t: string; items: any[]; id: string }) => <section><div className="sect-h"><h2>{t}</h2><p>{items.length}</p></div>{items.length ? items.map((x) => <article key={x.clause_type} className="mod stack" style={{ gap: 8 }}><div className="row between"><h3>{clauseName(x.clause_type)}</h3>{x.risk != null && <Sev s={bandOf(x.risk)}>{score(x.risk)}</Sev>}</div><blockquote className="quote">{x.quote}</blockquote><Link className="sm" to={`/w/${id}`}>Page {x.page}</Link></article>) : <p className="sm soft">None.</p>}</section>;
  return <><section className="sect equation"><div className="t"><b>{score(c.a.overall_risk_score)}</b><span>{base(c.a.name)}</span></div><span className="op">to</span><div className="t total"><b>{score(c.b.overall_risk_score)}</b><span>{base(c.b.name)}</span></div><div className="t" style={{ marginLeft: 24 }}><span style={{ maxWidth: '30ch', color: 'var(--ink)', fontSize: 'var(--t-4)' }}>{Math.abs(d) < 0.05 ? 'The overall risk did not change.' : `The revision is ${Math.abs(d).toFixed(1)} points ${d > 0 ? 'riskier' : 'safer'}.`}</span><Sev s={c.b.band}>{cap(c.b.band)}</Sev></div></section>
    {moved.length > 0 && <section className="sect"><div className="sect-h"><h2>Clauses whose severity moved</h2><p>Rated in both versions</p></div><Slope rows={moved} /></section>}
    <section className="sect"><div className="sect-h"><h2>Reworded clauses</h2><p>{plural(c.modified_clauses.length, 'clause')}</p></div>{c.modified_clauses.length ? c.modified_clauses.map((m: any) => <Mod key={m.clause_type} m={m} />) : <p className="sm soft">None.</p>}</section>
    <div className="two sect" style={{ gridTemplateColumns: '1fr 1fr' }}><List t="Added" items={c.added_clauses} id={b} /><List t="Removed" items={c.removed_clauses} id={a} /></div><p className="hint sect">{c.method}</p></>;
}
function Mod({ m }: { m: any }) {
  const [l, r] = useMemo(() => diff(m.old, m.new), [m]);
  return <article className="mod"><div className="row between" style={{ marginBottom: 12 }}><h3>{clauseName(m.clause_type)}</h3>{m.risk_before != null && m.risk_after != null && <span className="sm soft">{m.risk_before === m.risk_after ? `Severity stays at ${score(m.risk_after)}` : `Severity ${score(m.risk_before)} to ${score(m.risk_after)}`}</span>}</div><div className="versus"><p className="contract">{l.map(([t, x], i) => (x ? <del key={i}>{t} </del> : <span key={i}>{t} </span>))}</p><p className="contract">{r.map(([t, x], i) => (x ? <ins key={i}>{t} </ins> : <span key={i}>{t} </span>))}</p></div></article>;
}
