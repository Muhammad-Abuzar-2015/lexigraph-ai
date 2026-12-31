/* Original illustrations, drawn for LexiGraph as plain SVG. They use the theme's own colours, so they follow light and dark. */
import type { ReactNode } from 'react';

const Frame = ({ w, h, label, children }: { w: number; h: number; label: string; children: ReactNode }) => <svg className="art" viewBox={`0 0 ${w} ${h}`} role="img" aria-label={label} fill="none" strokeLinecap="round" strokeLinejoin="round">{children}</svg>;
const INK = 'var(--ink)', SOFT = 'var(--line-2)', CARD = 'var(--card)', MARK = 'var(--mark)', AMB = '#A77B43', FOR = 'var(--forest)';
/** Lines of "text": each number is a line length, a negative one is a paragraph break. */
const Lines = ({ x, y, rows, gap = 9, c = SOFT }: { x: number; y: number; rows: number[]; gap?: number; c?: string }) => { let at = y; return <>{rows.map((r, i) => { if (r < 0) { at += gap * 0.9; return null; } const l = <path key={i} d={`M${x} ${at}h${r}`} stroke={c} strokeWidth="2.6" />; at += gap; return l; })}</>; };
const Sheet = ({ x, y, w = 120, h = 156, fold = 18 }: { x: number; y: number; w?: number; h?: number; fold?: number }) => <><path d={`M${x} ${y}h${w - fold}l${fold} ${fold}v${h - fold}h${-w}z`} fill={CARD} stroke={INK} strokeWidth="1.5" /><path d={`M${x + w - fold} ${y}v${fold}h${fold}`} stroke={INK} strokeWidth="1.5" /></>;

/** An empty desk: two contracts, one with a passage marked. */
export const ArtDocuments = () => <Frame w={360} h={220} label="Two contracts on a desk, one with a sentence marked">
  <path d="M8 198h344" stroke={INK} strokeWidth="1.5" /><g transform="rotate(-7 120 110)"><Sheet x={62} y={34} /><Lines x={76} y={66} rows={[62, 88, 80, -1, 90, 84, 52, -1, 88, 70]} /></g>
  <g transform="rotate(3 230 110)"><Sheet x={164} y={24} w={128} h={168} /><Lines x={180} y={54} rows={[54]} c={INK} /><rect x="176" y="85" width="100" height="24" fill={MARK} /><Lines x={180} y={72} rows={[94, 90, 92, 70, -1, 94, 88, 94, 60]} gap={10} /></g>
  <path d="M318 197l14-92a6 6 0 0 1 12 2l-14 91z" fill={FOR} /><path d="M318 197l-1 9 13-7" stroke={INK} strokeWidth="1.5" /></Frame>;

/** Two readers, one page, one agreed passage. */
export const ArtTwoReaders = () => <Frame w={520} h={220} label="Two readers mark the same page separately. Where both agree, one passage is kept.">
  <Sheet x={196} y={22} w={128} h={176} /><Lines x={212} y={52} rows={[50]} c={INK} /><rect x="208" y="82" width="102" height="25" fill={MARK} /><Lines x={212} y={70} rows={[92, 96, 88, 60, -1, 96, 90, 94, 72, -1, 84]} gap={10} />
  <g stroke={INK} strokeWidth="1.5"><rect x="8" y="60" width="124" height="60" rx="4" fill={CARD} /><rect x="388" y="60" width="124" height="60" rx="4" fill={CARD} /></g>
  <g fill={INK} fontFamily="var(--sans)" fontSize="13" fontWeight="500"><text x="20" y="86">CUAD model</text><text x="402" y="86">Language model</text></g><g fill="var(--ink-2)" fontFamily="var(--sans)" fontSize="11.5"><text x="20" y="104">on this computer</text><text x="402" y="104">the one you chose</text></g>
  <path d="M132 90C164 90 176 92 206 93M388 90C356 90 342 92 312 93" stroke={AMB} strokeWidth="1.6" /><circle cx="132" cy="90" r="3.4" fill={AMB} /><circle cx="388" cy="90" r="3.4" fill={AMB} /></Frame>;

/** 41 slots: a contract fills some of them. Filled and empty come from a real sample review. */
export function ArtCategories({ found }: { found: number }) {
  return <Frame w={410} h={150} label={`41 categories, ${found} of them found in the sample contract`}>{Array.from({ length: 41 }, (_, i) => { const c = i % 11, r = Math.floor(i / 11), on = (i * 17) % 41 < found; return <g key={i} transform={`translate(${6 + c * 37} ${6 + r * 37})`}><rect width="28" height="28" rx="2" fill={on ? MARK : CARD} stroke={on ? AMB : SOFT} strokeWidth="1.3" /><path d="M6 10h16M6 15h13M6 20h9" stroke={on ? '#7C5928' : SOFT} strokeWidth="1.8" /></g>; })}</Frame>;
}

/** Held-out data stays behind a wall the training contracts cannot cross. */
export const ArtHeldOut = () => <Frame w={360} h={190} label="Training contracts on one side of a wall, test contracts on the other">
  {[0, 1, 2, 3].map((i) => <g key={i} transform={`translate(${10 + i * 15} ${44 - i * 9})`}><Sheet x={0} y={0} w={78} h={104} fold={13} />{i === 3 && <Lines x={11} y={24} rows={[40, 56, 52, -1, 56, 50, 34]} gap={8} />}</g>)}
  <path d="M214 8v168" stroke={INK} strokeWidth="5" strokeLinecap="butt" />
  <Sheet x={256} y={34} w={82} h={110} fold={13} /><Lines x={268} y={60} rows={[40, 58, 54, -1, 58, 50, 58, 30]} gap={8} /><g fill="var(--ink-2)" fontFamily="var(--sans)" fontSize="12"><text x="10" y="178">Learned from</text><text x="256" y="178">Only tested on</text></g></Frame>;

/** A pen over a signature line: nothing is released without a decision. */
export const ArtDecision = () => <Frame w={360} h={200} label="A pen above a signature line">
  <Sheet x={54} y={14} w={170} h={176} fold={22} /><Lines x={74} y={50} rows={[70]} c={INK} /><Lines x={74} y={68} rows={[128, 120, 130, 84]} gap={10} /><path d="M74 150h108" stroke={INK} strokeWidth="1.5" /><path d="M80 146c10-22 18-22 16-6s10-14 18-10-4 14 8 10 10-12 20-8 6 8 18 5" stroke={AMB} strokeWidth="2.2" />
  <g transform="translate(178 142) rotate(-42)"><path d="M0 0l20-8h96a8 8 0 0 1 0 16h-96z" fill={FOR} /><path d="M0 0l20-8v16z" fill={CARD} stroke={INK} strokeWidth="1.5" /><path d="M94-8v16" stroke="var(--forest-ink)" strokeWidth="2" /></g></Frame>;

/** Two versions of one page with the changed line joined across. */
export const ArtCompare = () => <Frame w={360} h={190} label="Two versions of a contract with one changed sentence joined by a line">
  <Sheet x={24} y={16} w={124} h={160} /><Sheet x={212} y={16} w={124} h={160} /><Lines x={40} y={46} rows={[56]} c={INK} /><Lines x={228} y={46} rows={[56]} c={INK} /><rect x="36" y="82" width="100" height="14" fill="var(--high-w)" /><rect x="224" y="82" width="100" height="24" fill="var(--low-w)" />
  <Lines x={40} y={64} rows={[92, 88, 84, 90, -1, 92, 80, 88]} gap={12} /><Lines x={228} y={64} rows={[92, 88, 90, 56, 90, -1, 92, 80]} gap={12} /><path d="M136 89C166 89 188 93 224 93" stroke={AMB} strokeWidth="1.6" /><circle cx="136" cy="89" r="3.2" fill={AMB} /></Frame>;
