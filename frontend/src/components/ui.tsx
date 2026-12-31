import { AnimatePresence, motion } from 'motion/react';
import { Dialog as D, DropdownMenu as M, Select as S, Switch as Sw, Tooltip as T } from 'radix-ui';
import { type ReactNode, createContext, useCallback, useContext, useId, useRef, useState } from 'react';
import { cap, pct } from '../lib';
import type { Severity, Status } from '../types';

export const OUT = [0.22, 1, 0.36, 1] as const;

const P: Record<string, ReactNode> = {
  grid: <path d="M4 5h7v6H4zM13 5h7v14h-7zM4 13h7v6H4z" />, check: <path d="M5 12.5l4.5 4.5L19 7.5" />, doc: <path d="M6 3.5h8.5L18 7v13.5H6zM14 3.5V7.5h4M9 12h6M9 15.5h6" />,
  compare: <path d="M5 4.5h5.5v15H5zM13.5 4.5H19v15h-5.5z" />, book: <path d="M5 4.5h12.5a1.5 1.5 0 0 1 1.5 1.5v13.5H7a2 2 0 0 1-2-2zM5 17.5a2 2 0 0 1 2-2h12" />, sliders: <path d="M4 8h9M17 8h3M4 16h3M11 16h9M15 5.8v4.4M9 13.8v4.4" />,
  plus: <path d="M12 5v14M5 12h14" />, up: <path d="M12 16V5M7 10l5-5 5 5M5 19.5h14" />, down: <path d="M12 5v11M7 11l5 5 5-5M5 19.5h14" />, x: <path d="M6 6l12 12M18 6L6 18" />, more: <path d="M6 12h.01M12 12h.01M18 12h.01" strokeWidth={2.6} />,
  gauge: <path d="M4 19.5h16M6.5 16V9.5M12 16V4.5M17.5 16v-4" />, note: <path d="M5 4.5h14v10l-5 5H5zM14 19.5v-5h5" />, stop: <path d="M7 7h10v10H7z" />,
  chev: <path d="M8 10l4 4 4-4" />, left: <path d="M14 7l-5 5 5 5" />, right: <path d="M10 7l5 5-5 5" />, play: <path d="M8 5.5v13l10.5-6.5z" fill="currentColor" stroke="none" />, pause: <path d="M8 5.5v13M16 5.5v13" strokeWidth={2.6} />,
  sun: <path d="M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4" />, moon: <path d="M19.5 14.2A8 8 0 0 1 9.8 4.5a8 8 0 1 0 9.7 9.7z" />,
  trash: <path d="M5 7h14M9.5 7V4.5h5V7M7 7l.8 12.5h8.4L17 7" />, graph: <path d="M4 5h16v4H4zM4 15h6v4H4zM14 15h6v4h-6zM7 9v6M17 9v6" />, menu: <path d="M4 7h16M4 12h16M4 17h16" />, clock: <path d="M12 4a8 8 0 1 0 0 16 8 8 0 0 0 0-16zM12 8v4.5l3 1.8" />, half: <><path d="M12 4a8 8 0 1 0 0 16 8 8 0 0 0 0-16z" /><path d="M12 4a8 8 0 0 1 0 16z" fill="currentColor" stroke="none" /></>, warn: <path d="M12 4.5l8.5 15h-17zM12 10v4.5M12 17h.01" />, hand: <path d="M12 4a8 8 0 1 0 0 16 8 8 0 0 0 0-16zM10 9.5v5M14 9.5v5" />,
};
export const Icon = ({ n, s = 18 }: { n: string; s?: number }) => <svg width={s} height={s} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.6} strokeLinecap="round" strokeLinejoin="round" aria-hidden>{P[n]}</svg>;
export const Mark = ({ s = 22 }: { s?: number }) => <svg width={s} height={s} viewBox="0 0 24 24" fill="none" strokeWidth={2.2} aria-hidden><path d="M5 3v18h13" stroke="currentColor" /><path d="M10 8h9M10 13h5" stroke="#C9A46C" /></svg>;

export const Sev = ({ s, children }: { s: Severity; children?: ReactNode }) => <span className={`sev sev-${s}`}>{children ?? (s === 'informational' ? 'Not rated' : cap(s))}</span>;
const ST: Record<Status, [string, string, string]> = {
  queued: ['clock', 'Queued', 'var(--ink-3)'], running: ['half', 'Analysing', 'var(--ink)'], awaiting_review: ['hand', 'Needs your decision', 'var(--medium-t)'], completed: ['check', 'Complete', 'var(--low-t)'],
  completed_with_warnings: ['check', 'Complete, with notes', 'var(--low-t)'], failed: ['warn', 'Did not finish', 'var(--critical-t)'], cancelled: ['x', 'Cancelled', 'var(--ink-3)'] };
export const StatusText = ({ s }: { s: Status }) => <span className="status"><span style={{ color: ST[s][2], display: 'inline-flex' }}><Icon n={ST[s][0]} s={16} /></span>{ST[s][1]}</span>;

export const Conf = ({ v }: { v: number }) => <span className="conf" role="img" aria-label={`Confidence ${pct(v)}`}><svg width="29" height="10">{[0, 1, 2, 3, 4].map((i) => <rect key={i} x={i * 6} width="4" height="10" className={i < Math.round(v * 5) ? 'f' : ''} />)}</svg>{v >= 0.995 ? 'Over 99%' : pct(v)} sure</span>;

export const Tip = ({ text, children, side = 'top' }: { text: ReactNode; children: ReactNode; side?: 'top' | 'right' | 'bottom' | 'left' }) => <T.Root><T.Trigger asChild>{children}</T.Trigger><T.Portal><T.Content className="tip" side={side} sideOffset={7} collisionPadding={10}>{text}</T.Content></T.Portal></T.Root>;

export function Menu({ trigger, children }: { trigger: ReactNode; children: ReactNode }) {
  return <M.Root><M.Trigger asChild>{trigger}</M.Trigger><M.Portal><M.Content className="menu" align="end" sideOffset={6} collisionPadding={10}>{children}</M.Content></M.Portal></M.Root>;
}
export const MenuItem = ({ onSelect, danger, children }: { onSelect: () => void; danger?: boolean; children: ReactNode }) => <M.Item className={`menu-item ${danger ? 'danger' : ''}`} onSelect={onSelect}>{children}</M.Item>;
export const MenuSep = () => <M.Separator className="menu-sep" />;

export function Select({ value, onChange, options, label, placeholder, small }: { value: string; onChange: (v: string) => void; options: [string, string][]; label: string; placeholder?: string; small?: boolean }) {
  return <S.Root value={value} onValueChange={onChange}><S.Trigger className={`select ${small ? 'sm' : ''}`} aria-label={label}><S.Value placeholder={placeholder} /><S.Icon><Icon n="chev" s={16} /></S.Icon></S.Trigger>
    <S.Portal><S.Content className="menu" position="popper" sideOffset={5} collisionPadding={10}><S.Viewport>{options.map(([v, t]) => <S.Item key={v} value={v} className="menu-item"><S.ItemText>{t}</S.ItemText></S.Item>)}</S.Viewport></S.Content></S.Portal></S.Root>;
}
export function Toggle({ on, set, title, hint }: { on: boolean; set: (v: boolean) => void; title: string; hint?: string }) {
  const id = useId();
  return <div className="check"><Sw.Root id={id} className="switch" checked={on} onCheckedChange={set}><Sw.Thumb /></Sw.Root><label htmlFor={id}><span className="label">{title}</span>{hint && <span className="hint" style={{ display: 'block' }}>{hint}</span>}</label></div>;
}

/** Dialog with a real exit: enters from slightly below, leaves by fading only. */
export function Dialog({ open, onClose, title, children }: { open: boolean; onClose: () => void; title: string; children: ReactNode }) {
  const back = useRef<HTMLElement | null>(null); if (open && !back.current) back.current = document.activeElement as HTMLElement; if (!open && back.current && !document.querySelector('.dialog')) back.current = null;
  return <D.Root open={open} onOpenChange={(o) => !o && onClose()}><AnimatePresence>{open && <D.Portal forceMount>
    <D.Overlay asChild forceMount><motion.div className="scrim" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.18 }} /></D.Overlay>
    <D.Content asChild forceMount aria-describedby={undefined} onCloseAutoFocus={(e) => { e.preventDefault(); back.current?.focus(); back.current = null; }}><motion.div className="dialog" initial={{ opacity: 0, x: '-50%', y: 'calc(-50% + 12px)' }} animate={{ opacity: 1, x: '-50%', y: '-50%' }} exit={{ opacity: 0, transition: { duration: 0.12 } }} transition={{ duration: 0.26, ease: OUT }}>
      <div className="row between" style={{ alignItems: 'flex-start', marginBottom: 14 }}><D.Title asChild><h2>{title}</h2></D.Title><D.Close asChild><button className="btn quiet icon sm" aria-label="Close"><Icon n="x" /></button></D.Close></div>{children}
    </motion.div></D.Content></D.Portal>}</AnimatePresence></D.Root>;
}

type Ask = { title: string; text: string; action: string; danger?: boolean };
const Ctx = createContext<{ toast: (m: string, err?: boolean) => void; confirm: (a: Ask) => Promise<boolean> }>(null!);
export const useFeedback = () => useContext(Ctx);
export function Feedback({ children }: { children: ReactNode }) {
  const [list, setList] = useState<{ id: number; m: string; err?: boolean }[]>([]); const [ask, setAsk] = useState<Ask | null>(null); const done = useRef<(v: boolean) => void>(() => {}); const n = useRef(0); const last = useRef<Ask | null>(null);
  const toast = useCallback((m: string, err?: boolean) => { const id = ++n.current; setList((l) => [...l.slice(-2), { id, m, err }]); setTimeout(() => setList((l) => l.filter((t) => t.id !== id)), err ? 8000 : 3600); }, []);
  const confirm = useCallback((a: Ask) => new Promise<boolean>((r) => { done.current = r; last.current = a; setAsk(a); }), []);
  const end = (v: boolean) => { setAsk(null); done.current(v); };
  const a = ask ?? last.current;
  return <Ctx.Provider value={{ toast, confirm }}>{children}
    <Dialog open={!!ask} onClose={() => end(false)} title={a?.title ?? ''}><p className="soft">{a?.text}</p><div className="row" style={{ justifyContent: 'flex-end', marginTop: 24 }}><button className="btn quiet" onClick={() => end(false)}>Cancel</button><button className={`btn ${a?.danger ? 'danger' : 'primary'}`} onClick={() => end(true)}>{a?.action}</button></div></Dialog>
    <div className="toasts" role="status" aria-live="polite"><AnimatePresence>{list.map((t) => <motion.div layout key={t.id} className={`toast ${t.err ? 'err' : ''}`} initial={{ opacity: 0, y: 14 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, transition: { duration: 0.12 } }} transition={{ duration: 0.24, ease: OUT }}>{t.m}</motion.div>)}</AnimatePresence></div>
  </Ctx.Provider>;
}

export function Tabs<K extends string>({ items, value, onChange, id }: { items: [K, string, number?][]; value: K; onChange: (k: K) => void; id: string }) {
  const refs = useRef<Record<string, HTMLButtonElement | null>>({});
  return <div className="tabs" role="tablist" onKeyDown={(e) => { const d = e.key === 'ArrowRight' ? 1 : e.key === 'ArrowLeft' ? -1 : 0; if (!d) return; const i = items.findIndex(([k]) => k === value); const nx = items[(i + d + items.length) % items.length][0]; onChange(nx); refs.current[nx]?.focus(); }}>
    {items.map(([k, t, n]) => <button key={k} ref={(el) => { refs.current[k] = el; }} role="tab" className="tab" aria-selected={k === value} tabIndex={k === value ? 0 : -1} onClick={() => onChange(k)}>{t}{n != null && <span className="n">{n}</span>}{k === value && <motion.span layoutId={`tab-${id}`} className="bar" transition={{ duration: 0.24, ease: OUT }} />}</button>)}</div>;
}
/** Height + opacity disclosure; interruptible, and the exit is quicker than the entrance. */
export const Expand = ({ open, children }: { open: boolean; children: ReactNode }) => <AnimatePresence initial={false}>{open && <motion.div initial={{ height: 0, opacity: 0 }} animate={{ height: 'auto', opacity: 1 }} exit={{ height: 0, opacity: 0, transition: { duration: 0.16, ease: OUT } }} transition={{ duration: 0.26, ease: OUT }} style={{ overflow: 'hidden' }}>{children}</motion.div>}</AnimatePresence>;

export const Problem = ({ error, retry }: { error: unknown; retry?: () => void }) => <div className="empty"><h2>This page could not load</h2><p className="soft">{(error as Error)?.message ?? 'Unknown error'}</p>{retry && <button className="btn" onClick={retry}>Try again</button>}</div>;
export const Loading = ({ h = 320 }: { h?: number }) => <div aria-busy="true" aria-label="Loading"><div className="sk" style={{ height: 44, width: 300, marginBottom: 32 }} /><div className="sk" style={{ height: h }} /></div>;
