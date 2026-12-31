import { type ReactNode, useRef, useState } from 'react';
import { useSize } from '../hooks';
import { clauseName, pct } from '../lib';
import type { Bench, CatStat } from '../types';

/* Charts for the dataset and model screens. One axis each, series colours in a fixed order, hover on every mark, and a table beside or below. */
export const MODEL: Record<string, { name: string; color: string; the: string }> = { 'cuad-combined': { name: 'Both together', color: 'var(--s1)', the: 'the RoBERTa and linear models together' }, 'cuad-linear': { name: 'Linear model', color: 'var(--s2)', the: 'the linear model' }, 'cuad-roberta': { name: 'RoBERTa, fine-tuned', color: 'var(--s3)', the: 'the fine-tuned RoBERTa model' } };
export const Key = ({ items }: { items: [string, string][] }) => <ul className="key">{items.map(([t, c]) => <li key={t}><i style={{ background: c }} />{t}</li>)}</ul>;

type Pt = { x: number; y: number; note?: string };
export function LinePlot({ series, xLabel, yLabel, xMax = 1, yMax = 1, fmt = pct, xFmt = pct, height = 280, diagonal, refs = [], label }: { series: { name: string; color: string; points: Pt[]; dots?: boolean }[]; xLabel: string; yLabel: string; xMax?: number; yMax?: number; fmt?: (n: number) => string; xFmt?: (n: number) => string; height?: number; diagonal?: string; refs?: { x: number; text: string }[]; label: string }) {
  const box = useRef<HTMLDivElement>(null), w = useSize(box) || 600; const L = 62, R = 24, T = 12, B = 42; const iw = Math.max(80, w - L - R), ih = height - T - B; const X = (v: number) => L + (v / xMax) * iw, Y = (v: number) => T + (1 - v / yMax) * ih;
  const [at, setAt] = useState<number | null>(null); const ticks = [0, 0.25, 0.5, 0.75, 1];
  const near = at == null ? [] : series.map((s) => ({ s, p: s.points.reduce<Pt | null>((b, p) => (!b || Math.abs(p.x - at) < Math.abs(b.x - at) ? p : b), null)! })).filter((n) => n.p);
  const move = (e: React.PointerEvent) => { const r = box.current!.getBoundingClientRect(); setAt(Math.max(0, Math.min(xMax, ((e.clientX - r.left - L) / iw) * xMax))); };
  return <div className="plotbox" ref={box}><svg width={w} height={height} role="img" aria-label={label} onPointerMove={move} onPointerLeave={() => setAt(null)}>
    {ticks.map((t) => <g key={t}><line x1={L} x2={L + iw} y1={Y(t * yMax)} y2={Y(t * yMax)} className="grid" /><text x={L - 8} y={Y(t * yMax) + 4} textAnchor="end">{fmt(t * yMax)}</text><text x={X(t * xMax)} y={T + ih + 18} textAnchor="middle">{xFmt(t * xMax)}</text></g>)}
    {diagonal && <><line x1={X(0)} y1={Y(0)} x2={X(xMax)} y2={Y(yMax)} className="ref" /><text x={X(xMax * 0.03)} y={Y(yMax * 0.93)} className="reft">{diagonal}</text></>}{refs.map((r) => <g key={r.text}><line x1={X(r.x)} x2={X(r.x)} y1={T} y2={T + ih} className="ref" /><text x={X(r.x) - 6} y={T + 12} textAnchor="end" className="reft">{r.text}</text></g>)}
    {series.map((s) => <g key={s.name}><path d={s.points.map((p, i) => `${i ? 'L' : 'M'}${X(p.x).toFixed(1)} ${Y(p.y).toFixed(1)}`).join('')} fill="none" stroke={s.color} strokeWidth="2" strokeLinejoin="round" />{s.dots && s.points.map((p, i) => <circle key={i} cx={X(p.x)} cy={Y(p.y)} r="4" fill={s.color} stroke="var(--paper)" strokeWidth="2" />)}</g>)}
    {at != null && near.length > 0 && <><line x1={X(near[0].p.x)} x2={X(near[0].p.x)} y1={T} y2={T + ih} className="cross" />{near.map(({ s, p }) => <circle key={s.name} cx={X(p.x)} cy={Y(p.y)} r="4.5" fill={s.color} stroke="var(--card)" strokeWidth="2" />)}</>}
    <text x={L + iw / 2} y={height - 6} textAnchor="middle" className="axt">{xLabel}</text><text transform={`translate(11 ${T + ih / 2}) rotate(-90)`} textAnchor="middle" className="axt">{yLabel}</text></svg>
    {at != null && near.length > 0 && <div className="plot-tip" style={{ left: Math.min(w - 200, Math.max(L, X(near[0].p.x) + 14)), top: T + 8 }}>{near.map(({ s, p }) => <p key={s.name}><i style={{ background: s.color }} /><span>{s.name}</span><b>{fmt(p.y)}</b>{p.note && <small>{p.note}</small>}</p>)}<p className="at">{xLabel} {xFmt(near[0].p.x)}</p></div>}</div>;
}

const SPL = [['train', 'Training', 'var(--s1)'], ['validation', 'Validation', 'var(--s2)'], ['test', 'Test', 'var(--s3)']] as const;
export const SplitKey = () => <Key items={SPL.map(([, t, c]) => [t, c])} />;
/** Contracts containing each category, split by how the contracts are used. */
export function CategoryBars({ rows, value, onPick, picked }: { rows: CatStat[]; value: 'contracts' | 'annotations'; onPick: (n: string) => void; picked: string | null }) {
  const max = Math.max(...rows.map((r) => r[value]));
  return <div className="catbars" role="list">{rows.map((r) => <button key={r.name} role="listitem" aria-current={picked === r.name} onClick={() => onPick(r.name)} title={SPL.map(([k, t]) => `${t} ${r.by_split[k][value]}`).join(', ')}><span className="trunc">{clauseName(r.name)}</span><span className="lane">{SPL.map(([k, , c]) => r.by_split[k][value] > 0 && <i key={k} style={{ width: `${(r.by_split[k][value] / max) * 100}%`, background: c }} />)}</span><span className="n">{r[value].toLocaleString()}</span></button>)}</div>;
}
/** One row per category, one dot per model. */
export function F1Dots({ runs, order, onPick, picked }: { runs: Bench[]; order: string[]; onPick: (n: string) => void; picked: string }) {
  return <div className="dots" role="list"><div className="dots-ax" aria-hidden><span />{<span className="lane">{[0, 25, 50, 75, 100].map((t) => <em key={t} style={{ left: `${t}%` }}>{t}%</em>)}</span>}<span /></div>{order.map((c) => { const v = runs.map((r) => ({ r, s: r.per_category.find((x) => x.category === c)! })); const xs = v.map((x) => x.s.f1); if (!v[0].s.annotations) return <button key={c} role="listitem" aria-current={picked === c} onClick={() => onPick(c)}><span className="trunc">{clauseName(c)}</span><span className="faint">None here to test on</span><span className="n">0</span></button>; return <button key={c} role="listitem" aria-current={picked === c} onClick={() => onPick(c)} title={v.map((x) => `${MODEL[x.r.model].name}: F1 ${pct(x.s.f1)}, precision ${pct(x.s.precision)}, recall ${pct(x.s.recall)}`).join('\n')}><span className="trunc">{clauseName(c)}</span><span className="lane">{v.length > 1 && <u style={{ left: `${Math.min(...xs) * 100}%`, width: `${(Math.max(...xs) - Math.min(...xs)) * 100}%` }} />}{v.map((x) => <i key={x.r.model} style={{ left: `${x.s.f1 * 100}%`, background: MODEL[x.r.model].color }} />)}</span><span className="n">{v[0].s.annotations}</span></button>; })}</div>;
}
/** Contract-level confusion matrix for one category. */
export function Confusion({ tp, fp, fn, tn }: { tp: number; fp: number; fn: number; tn: number }) {
  const m = Math.max(tp, fp, fn, tn, 1); const cell = (n: number, t: string, good: boolean): ReactNode => <div className="cm" style={{ background: `color-mix(in oklab, ${good ? 'var(--s1)' : 'var(--high)'} ${Math.round((n / m) * 46)}%, var(--card))` }}><b>{n}</b><span>{t}</span></div>;
  return <div className="confusion"><span /><span className="ax">Model says present</span><span className="ax">Model says absent</span><span className="ax">Annotated</span>{cell(tp, 'found', true)}{cell(fn, 'missed', false)}<span className="ax">Not annotated</span>{cell(fp, 'false alarm', false)}{cell(tn, 'rightly silent', true)}</div>;
}
