import type { ReactNode } from 'react';
import report from '../sample/services_agreement.report.json';
import { clauseName, score } from '../lib';
import type { Clause, Risk } from '../types';

export const sample = report as unknown as import('../types').Report;
export const sampleRisks = [...sample.risks].sort((a, b) => b.severity_score - a.severity_score);
/** The text of samples/services_agreement.pdf, sections 3 to 7. Marks are placed by finding each reported quote in it. */
const TEXT: [string, string[]][] = [
  ['3. Termination', ['The Provider may terminate this Agreement for convenience at any time upon ten (10) days\' prior written notice to the Client. The Client may terminate this Agreement only for material breach that remains uncured for ninety (90) days.', 'Upon termination, the Provider shall continue to provide transition services for a period of thirty (30) days at the then-current rates.']],
  ['4. Intellectual property', ['All work product, deliverables and inventions created by the Provider in connection with this Agreement shall be owned exclusively by the Provider, and the Client hereby assigns to the Provider all right, title and interest in any feedback or improvements.', 'The Provider grants the Client a non-exclusive, non-transferable license to use the deliverables solely for the Client\'s internal business purposes during the term.']],
  ['5. Liability and indemnity', ['The Client shall indemnify and hold harmless the Provider from any and all claims arising out of the Client\'s use of the Services. The Client\'s liability under this Agreement shall be unlimited.', 'In no event shall the Provider\'s aggregate liability exceed the fees paid by the Client in the preceding one (1) month.']],
  ['6. Restrictive covenants', ['During the term and for a period of five (5) years thereafter, the Client shall not, directly or indirectly, engage in any business that competes with the Provider anywhere in the world. The Provider shall have the exclusive right to supply analytics services to the Client.', 'Neither party shall directly or indirectly solicit any employees of the other party during the term of this Agreement.']],
  ['7. General', ['Neither party may assign this Agreement without the prior written consent of the other party. This Agreement shall be governed by and construed in accordance with the laws of the State of New York.']],
];
const norm = (s: string) => s.replace(/[’‘]/g, "'").replace(/\s+/g, ' ');
const worst = (c: Clause): Risk | undefined => sampleRisks.find((r) => r.clause_id === c.id);

export type Stage = 'select' | 'read' | 'classify' | 'rate' | 'verify' | 'report';
export function SamplePage({ stage, active, onPick }: { stage: Stage; active?: string; onPick?: (id: string) => void }) {
  let no = 0; const lead = sampleRisks.slice(0, 4).map((r) => r.clause_id);
  const para = (t: string) => {
    const hits = sample.clauses.map((c) => ({ c, at: t.indexOf(norm(c.evidence.quote)), len: norm(c.evidence.quote).length })).filter((h) => h.at >= 0).sort((a, b) => a.at - b.at); const out: ReactNode[] = []; let pos = 0;
    hits.forEach(({ c, at, len }) => { if (at < pos) return; const r = worst(c); out.push(t.slice(pos, at)); out.push(<span key={c.id} className={`mk ${active === c.id ? 'on' : ''} ${lead.includes(c.id) ? 'lead' : ''} sev-${r?.severity ?? 'informational'}`} data-mk={c.id} onClick={() => onPick?.(c.id)}>{t.slice(at, at + len)}</span>); pos = at + len; }); out.push(t.slice(pos)); return { out, hits };
  };
  return <div className={`sp stage-${stage}`}>{TEXT.map(([h, ps]) => <section key={h}><h4>{h}</h4>{ps.map((t) => { no++; const { out, hits } = para(t); return <div className="pr" key={no}><span className="pn" aria-hidden>{no}</span><p>{out}</p><span className="mg" aria-hidden>{hits.map(({ c }) => { const r = worst(c), rank = lead.indexOf(c.id); return <span key={c.id} className={`sev-${r?.severity ?? 'informational'} ${rank >= 0 ? 'lead' : ''}`}><i className="a">{clauseName(c.clause_types[0])}</i><i className="b">{r ? score(r.severity_score) : 'Not rated'}</i><i className="c">Found on page {c.evidence.page}</i><i className="d">{rank >= 0 ? ['First', 'Second', 'Third', 'Fourth'][rank] : ''}</i></span>; })}</span></div>; })}</section>)}</div>;
}
