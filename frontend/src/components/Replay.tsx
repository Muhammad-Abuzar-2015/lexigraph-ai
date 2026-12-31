import { useEffect, useRef, useState } from 'react';
import { ms, stepName } from '../lib';
import { say, spans } from '../run';
import type { RunEvent } from '../types';
import { Icon } from './ui';

/** Steps through recorded events. Each event is held long enough to read; the real timings are shown beside each step. */
export function useReplay(events: RunEvent[], hold = 420) {
  const [at, setAt] = useState<number | null>(null); const [playing, setPlaying] = useState(false);
  const pos = at ?? events.length;
  useEffect(() => { if (!playing) return; if (pos >= events.length) { setPlaying(false); setAt(null); return; }
    const e = events[pos - 1]; const t = setTimeout(() => setAt(pos + 1), e?.type === 'interrupt' ? hold * 4 : e?.type === 'route' ? hold * 1.6 : e?.type === 'node_started' ? hold : hold * 0.55); return () => clearTimeout(t); }, [playing, pos, events, hold]);
  return { pos, playing, seek: (n: number) => { setPlaying(false); setAt(n >= events.length ? null : Math.max(1, n)); }, toggle: () => { if (playing) setPlaying(false); else { if (pos >= events.length) setAt(1); setPlaying(true); } }, atEnd: at == null };
}
type R = ReturnType<typeof useReplay>;
export function Player({ events, r }: { events: RunEvent[]; r: R }) {
  const e = events[r.pos - 1];
  return <div className="player"><button className="btn" onClick={r.toggle}><Icon n={r.playing ? 'pause' : 'play'} s={16} />{r.playing ? 'Pause' : 'Replay run'}</button>
    <input type="range" min={1} max={Math.max(1, events.length)} value={r.pos} onChange={(x) => r.seek(+x.target.value)} aria-label="Position in the recorded run" aria-valuetext={e ? `${stepName(e.node)}: ${say(e)}` : ''} />
    <p className="now trunc" title={e ? say(e) : ''}><span className="faint">{r.pos} of {events.length}</span>{'  '}{e && <><b style={{ fontWeight: 500 }}>{stepName(e.node)}</b> {say(e)}</>}</p></div>;
}
export function Gantt({ events, onSeek, pos }: { events: RunEvent[]; onSeek?: (i: number) => void; pos?: number }) {
  const { list, total } = spans(events); const ref = useRef<HTMLDivElement>(null);
  return <div className="gantt" ref={ref}>{list.map((s) => <button key={s.index} onClick={() => onSeek?.(s.index + 1)} style={{ opacity: pos != null && s.index >= pos ? 0.35 : 1 }}><span className="trunc">{stepName(s.node)}</span>
    <span className="lane"><i className={s.human ? 'human' : ''} style={{ left: `${Math.min(97, (s.start / total) * 100)}%`, width: s.human ? 26 : `${((s.end - s.start) / total) * 100}%`, background: s.status === 'failed' ? 'var(--high)' : undefined }} /></span>
    <span className="n">{s.human ? (s.ms < 0 ? 'waiting' : ms(s.ms)) : ms(s.ms)}</span></button>)}</div>;
}
