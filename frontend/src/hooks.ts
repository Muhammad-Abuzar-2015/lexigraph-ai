import { useQuery } from '@tanstack/react-query';
import { type RefObject, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { api } from './api';
import { isActive } from './lib';
import type { RunEvent } from './types';

export const useHealth = () => useQuery({ queryKey: ['health'], queryFn: api.health, staleTime: 60_000 }).data;
export const usePortfolio = () => useQuery({ queryKey: ['portfolio'], queryFn: api.portfolio, refetchInterval: (q) => (q.state.data?.some((w) => isActive(w.status)) ? 1500 : 20_000) });
export const useWorkflow = (id: string) => useQuery({ queryKey: ['wf', id], queryFn: () => api.workflow(id), refetchInterval: (q) => (q.state.data && isActive(q.state.data.status) ? 900 : false) });

/** Appends only new events on each poll, and stops once the run has settled. */
export function useEvents(id: string, active: boolean) {
  const [events, set] = useState<RunEvent[]>([]); const [ready, setReady] = useState(false); const last = useRef(0);
  useEffect(() => { set([]); setReady(false); last.current = 0; }, [id]);
  useEffect(() => {
    let live = true, t = 0;
    const pull = async () => {
      try { const r = await api.events(id, last.current); if (!live) return; if (r.events.length) { last.current = r.events[r.events.length - 1].id; set((e) => [...e, ...r.events]); } setReady(true); } catch { /* the page's own query reports it */ }
      if (live && active) t = window.setTimeout(pull, 700);
    };
    pull(); return () => { live = false; clearTimeout(t); };
  }, [id, active]);
  return { events, ready };
}
export function useTheme(): ['light' | 'dark', () => void] {
  const [t, set] = useState<'light' | 'dark'>(() => (document.documentElement.dataset.theme as 'light' | 'dark') || 'light');
  useEffect(() => { document.documentElement.dataset.theme = t; }, [t]);
  return [t, () => set((p) => { const n = p === 'dark' ? 'light' : 'dark'; try { localStorage.setItem('lexigraph.theme', n); } catch { /* ignore */ } return n; })];
}
export function useTitle(t: string) { useEffect(() => { document.title = t ? `${t} | LexiGraph AI` : 'LexiGraph AI: clarity in every clause'; }, [t]); }
export function useSize<T extends HTMLElement>(ref: RefObject<T | null>) {
  const [w, set] = useState(0);
  useLayoutEffect(() => { if (!ref.current) return; const ro = new ResizeObserver(([e]) => set(e.contentRect.width)); ro.observe(ref.current); return () => ro.disconnect(); }, [ref]);
  return w;
}
/** Curve from one element to another inside a box. Re-measured each frame only while `active`, so it follows scrolling and resizing. */
export function useLeader(box: RefObject<HTMLElement | null>, from: () => Element | null | undefined, to: () => Element | null | undefined, active: boolean) {
  const path = useRef<SVGPathElement>(null), dot = useRef<SVGCircleElement>(null); const f = useRef(from), t = useRef(to); f.current = from; t.current = to;
  useEffect(() => {
    if (!active) { path.current?.setAttribute('d', ''); dot.current?.setAttribute('r', '0'); return; }
    let raf = 0, prev = '';
    const tick = () => {
      const b = box.current?.getBoundingClientRect(), a = f.current()?.getBoundingClientRect(), z = t.current()?.getBoundingClientRect(); let d = '';
      if (b && a && z && a.width && z.width) {
        const x1 = a.right - b.left, y1 = a.top + a.height / 2 - b.top, x2 = z.left - b.left, y2 = z.top + Math.min(z.height / 2, 24) - b.top;
        const flip = x2 < x1; const sx = flip ? a.left - b.left : x1, ex = flip ? z.right - b.left : x2, m = (sx + ex) / 2;
        if (y1 > 0 && y1 < b.height && y2 > 0 && y2 < b.height) d = `M${sx.toFixed(1)} ${y1.toFixed(1)} C${m.toFixed(1)} ${y1.toFixed(1)} ${m.toFixed(1)} ${y2.toFixed(1)} ${ex.toFixed(1)} ${y2.toFixed(1)}`;
        if (d !== prev) { path.current?.setAttribute('d', d); dot.current?.setAttribute('cx', String(sx)); dot.current?.setAttribute('cy', String(y1)); dot.current?.setAttribute('r', d ? '3' : '0'); prev = d; }
      }
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick); return () => cancelAnimationFrame(raf);
  }, [active, box]);
  return { path, dot };
}
