import { useQuery } from '@tanstack/react-query';
import { useEffect, useRef, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { api } from '../api';
import { AgentGraph } from '../components/AgentGraph';
import { Gantt, Player, useReplay } from '../components/Replay';
import { Loading, Problem, Select, StatusText } from '../components/ui';
import { useEvents, useTitle, useWorkflow } from '../hooks';
import { base, isActive, ms, plural, stepName } from '../lib';
import { runAt, say } from '../run';
import { WsBar } from './Workspace';

const KINDS: [string, string][] = [['all', 'All events'], ['route', 'Decisions'], ['node', 'Steps'], ['llm_call', 'Model calls'], ['tool_call', 'Tool calls'], ['human', 'People'], ['trouble', 'Retries and warnings']];
const kind = (t: string) => (t === 'node_retry' || t === 'node_failed' || t === 'warning' || t === 'workflow_failed' ? 'trouble' : t.startsWith('node') ? 'node' : ['interrupt', 'review_action', 'workflow_paused', 'workflow_resumed'].includes(t) ? 'human' : t);
export default function Observatory() {
  const { id } = useParams() as { id: string }; const w = useWorkflow(id), wf = w.data; useTitle(wf ? `How ${base(wf.filename)} was analysed` : 'Run');
  const g = useQuery({ queryKey: ['graph', id], queryFn: () => api.graph(id), staleTime: Infinity }); const { events, ready } = useEvents(id, !!wf && isActive(wf.status));
  const r = useReplay(events); const run = runAt(events, r.pos); const [pick, setPick] = useState<string | null>(null), [filter, setFilter] = useState('all'), [open, setOpen] = useState<number | null>(null); const listRef = useRef<HTMLDivElement>(null);
  useEffect(() => { if (r.atEnd && !r.playing) return; const el = listRef.current?.querySelector<HTMLElement>('[data-now="true"]'); if (el && listRef.current) listRef.current.scrollTop = el.offsetTop - listRef.current.offsetTop - 160; }, [r.pos, r.atEnd, r.playing]);
  if (w.error || g.error) return <div className="page"><Problem error={w.error ?? g.error} retry={() => { w.refetch(); g.refetch(); }} /></div>; if (!wf || !g.data || !ready) return <div className="page"><Loading h={420} /></div>;
  const all = runAt(events), live = isActive(wf.status), node = pick ? run.nodes[pick] : null;
  const list = events.map((e, i) => ({ e, i })).filter(({ e }) => (filter === 'all' || kind(e.type) === filter) && (!pick || e.node === pick));
  const llm = events.filter((e) => e.type === 'llm_call'); const tokens = llm.reduce((a, e) => a + (e.data.prompt_tokens || 0) + (e.data.completion_tokens || 0), 0);
  return <><WsBar wf={wf} at="run" /><div className="page" style={{ paddingTop: 28 }}>
    <div className="row between wrap" style={{ marginBottom: 18 }}><p className="soft" style={{ maxWidth: '72ch' }}>The supervisor made {plural(all.routes.length, 'decision')}. The steps used {plural(llm.length, 'model call')}{llm.some((e) => e.data.token_source === 'estimated') ? ` (about ${tokens.toLocaleString()} tokens, estimated)` : ` (${tokens.toLocaleString()} tokens)`} and {plural(events.filter((e) => e.type === 'tool_call').length, 'tool call')}. Everything here is read from the run’s saved event log.</p>{live ? <StatusText s={wf.status} /> : wf.status === 'awaiting_review' ? <Link className="btn primary sm" to={`/w/${id}/review`}>Review findings</Link> : <StatusText s={wf.status} />}</div>
    <div className="canvas"><AgentGraph graph={g.data} run={run} selected={pick} onPick={(n) => setPick((p) => (p === n ? null : n))} /></div>
    {!live && events.length > 1 && <Player events={events} r={r} />}
    <div className="obs sect" style={{ marginTop: 40 }}>
      <section aria-label="Timeline"><div className="sect-h"><h2>Time spent</h2><p>Time waiting for a person is hatched and left out of the scale</p></div><Gantt events={events} pos={r.atEnd ? undefined : r.pos} onSeek={(i) => r.seek(i)} /></section>
      <section aria-label="Events"><div className="sect-h" style={{ alignItems: 'center' }}><h2>{pick ? stepName(pick) : 'Event log'}</h2><div className="row" style={{ gap: 8 }}>{pick && <button className="btn sm quiet" onClick={() => setPick(null)}>Show all</button>}<Select small label="Filter events" value={filter} onChange={setFilter} options={KINDS} /></div></div>
        {node && <dl className="kv" style={{ marginBottom: 16 }}><dt>Ran</dt><dd>{plural(node.runs, 'time')}{node.retries > 0 && `, ${plural(node.retries, 'retry', 'retries')}`}</dd>{pick !== 'human_review' && <><dt>Working time</dt><dd>{ms(node.ms)}</dd></>}{node.llm > 0 && <><dt>Model</dt><dd>{plural(node.llm, 'call')}, {node.tokens.toLocaleString()} tokens</dd></>}{node.error && <><dt>Error</dt><dd style={{ color: 'var(--critical-t)', overflowWrap: 'anywhere' }}>{node.error}</dd></>}</dl>}
        <div className="events" ref={listRef}>{list.map(({ e, i }) => <div key={e.id}><button data-now={i === r.pos - 1} className={i >= r.pos ? 'future' : ''} style={i === r.pos - 1 && !r.atEnd ? { background: 'var(--medium-w)' } : undefined} aria-expanded={open === e.id} onClick={() => setOpen(open === e.id ? null : e.id)}><span className="mono xs faint" style={{ paddingTop: 2 }}>{((new Date(e.ts).getTime() - new Date(events[0].ts).getTime()) / 1000).toFixed(2)} s</span><span><b style={{ fontWeight: 500 }}>{stepName(e.node)}</b><br /><span className="soft">{say(e)}</span></span></button>{open === e.id && <pre className="json">{JSON.stringify(e.data, null, 2)}</pre>}</div>)}{!list.length && <p className="sm soft" style={{ padding: '14px 4px' }}>No events of this kind in this run.</p>}</div></section>
    </div></div></>;
}
