import { BaseEdge, EdgeLabelRenderer, Handle, type Edge, type EdgeProps, MarkerType, type Node, type NodeProps, Position, ReactFlow, ReactFlowProvider, useReactFlow } from '@xyflow/react';
import '@xyflow/react/dist/style.css';
import { memo, useEffect, useMemo, useRef, useState } from 'react';
import { useSize } from '../hooks';
import { ms, stepName } from '../lib';
import type { NodeRun, RunState } from '../run';
import type { Graph } from '../types';

/* Positions for the known topology. Which nodes and fixed edges exist comes from the compiled LangGraph (the /graph endpoint);
   an unknown node is placed on a spare row instead of being hidden. */
const W = 124, H = 58, CX = 134, CY = 72, TOP = 134;
const POS: Record<string, [number, number]> = { document_intelligence: [0, 0], security_scan: [0, 1], cuad_model: [1, 0], language_model: [1, 1], classification: [1, 2], risk_scoring: [2, 0], risk: [3, 0], retrieval: [2, 1], research: [3, 1], missing: [2, 2], conflicts: [3, 2], protections: [2, 3], evidence_check: [4, 0], verification: [4, 1], negotiation: [5, 0], human_review: [6, 0], report: [7, 0], quality_assurance: [7, 1], fail: [6, 2.6] };
const GAP = [0, 20, 40, 40, 60, 72, 72, 92];
const xy = (c: number, r: number) => ({ x: c * CX + GAP[c], y: TOP + r * CY });
const TARGET: Record<string, string> = { ingest: 'g:ingest', extraction: 'g:extraction', analysis: 'g:analysis', verify: 'g:verify', reporting: 'g:reporting' };
const leaf = (id: string) => id.split(':').pop()!;

type GD = { id: string; over: boolean; run?: NodeRun; sel: boolean; onPick?: (id: string) => void };
const sub = (r: NodeRun | undefined, over: boolean) => (!r || r.status === 'idle' ? (over ? 'Not used' : 'Not yet') : r.status === 'paused' ? 'Waiting for you' : r.status === 'running' ? 'Working' : r.status === 'failed' ? 'Failed' : [r.ms ? ms(r.ms) : 'Done', r.runs > 1 && `${r.runs} runs`, r.retries && `${r.retries} ${r.retries === 1 ? 'retry' : 'retries'}`].filter(Boolean).join(', '));
const Step = memo(({ data }: NodeProps<Node<GD>>) => { const s = data.run?.status ?? 'idle'; return <button className={`gn ${s} ${data.sel ? 'sel' : ''}`} onClick={() => data.onPick?.(data.id)} aria-label={`${stepName(data.id)}: ${sub(data.run, data.over)}`}>
  <Handle type="target" position={Position.Top} id="t" /><Handle type="target" position={Position.Left} id="l" /><b>{stepName(data.id)}</b><small>{sub(data.run, data.over)}</small><Handle type="source" position={Position.Left} id="sl" /><Handle type="source" position={Position.Right} id="r" /><Handle type="source" position={Position.Bottom} id="b" /></button>; });
const Sup = memo(({ data }: NodeProps<Node<{ n: number; sel: boolean; reason: string; onPick?: (id: string) => void }>>) => <button className={`gn sup ${data.sel ? 'sel' : ''}`} onClick={() => data.onPick?.('supervisor')}><b>Supervisor</b><small>{data.reason || 'Decides what runs next, and records why'}</small>{Object.keys(DROP).map((k) => <Handle key={k} id={k} type="source" position={Position.Bottom} style={{ left: DROP[k] }} />)}</button>);
const Group = memo(({ data }: NodeProps<Node<{ label: string }>>) => <div className="group"><Handle type="target" position={Position.Top} id="t" />{data.label}</div>);
const DROP: Record<string, number> = {};
const frame = (c: number, cols: number, rows: number, label: string) => ({ x: xy(c, 0).x - 12, y: TOP - 30, w: (cols - 1) * CX + W + 24, h: (rows - 1) * CY + H + 42, label });
const boxes: Record<string, { x: number; y: number; w: number; h: number; label: string }> = { ingest: frame(0, 1, 2, 'Reading'), extraction: frame(1, 1, 3, 'Clause extraction'), analysis: frame(2, 2, 4, 'Analysis, in parallel'), verify: frame(4, 1, 2, 'Verification'), reporting: frame(7, 1, 2, 'Report') };
const centre: Record<string, number> = Object.fromEntries(Object.entries(boxes).map(([k, b]) => [k, b.x + b.w / 2]));
['negotiation', 'human_review', 'fail'].forEach((k) => { centre[k] = xy(...POS[k]).x + W / 2; }); centre.fail += W / 2 + 5;
const LEFT = -12, RIGHT = xy(7, 0).x + W + 12; Object.entries(centre).forEach(([k, v]) => { DROP[k] = v - LEFT; });

function Drop({ sourceX: x, sourceY, targetY, data, markerEnd, id }: EdgeProps<Edge<{ order: string; live: boolean }>>) {
  return <><BaseEdge id={id} path={`M${x} ${sourceY}V${targetY}`} markerEnd={markerEnd} />{data?.order && <EdgeLabelRenderer><span className={`edge-n ${data.live ? 'live' : ''}`} style={{ transform: `translate(-50%,-50%) translate(${x}px,${(sourceY + targetY) / 2 - 3}px)` }}>{data.order}</span></EdgeLabelRenderer>}</>;
}
const nodeTypes = { step: Step, sup: Sup, box: Group }, edgeTypes = { drop: Drop };
const arrow = (c: string) => ({ type: MarkerType.ArrowClosed, color: c, width: 15, height: 15 });

function Inner({ graph, run, selected, onPick }: { graph: Graph; run: RunState; selected?: string | null; onPick?: (id: string) => void }) {
  const { nodes, edges } = useMemo(() => {
    const real = graph.nodes.map((n) => n.id).filter((id) => !id.includes('__') && id !== 'supervisor'); let spare = 0;
    const at = (id: string) => (POS[leaf(id)] ? xy(...POS[leaf(id)]) : { x: spare++ * CX, y: TOP + 4.4 * CY });
    const last = run.routes[run.routes.length - 1]; const fix = { draggable: false, connectable: false };
    const nodes: Node[] = [
      { id: 'supervisor', type: 'sup', position: { x: LEFT, y: 0 }, width: RIGHT - LEFT, height: 48, data: { sel: selected === 'supervisor', onPick, reason: last ? `Decision ${last.n}: ${last.reason}` : '' }, ...fix },
      ...Object.entries(boxes).filter(([k]) => real.some((r) => r.startsWith(k + ':'))).map(([k, b]) => ({ id: `g:${k}`, type: 'box', position: { x: b.x, y: b.y }, width: b.w, height: b.h, data: { label: b.label }, focusable: false, selectable: false, zIndex: -1, ...fix })),
      ...real.map((id) => { const k = leaf(id); return { id, type: 'step', position: at(id), width: W, height: H, focusable: false, data: { id: k, over: run.over, run: run.nodes[k], sel: selected === k, onPick }, ...fix }; })];
    const live = !run.over ? run.live : null;
    const edges: Edge[] = Object.keys(centre).filter((k) => nodes.some((n) => n.id === (TARGET[k] ?? k))).map((k) => {
      const taken = run.routes.filter((r) => r.target === k).map((r) => r.n), on = live === k;
      return { id: `s-${k}`, source: 'supervisor', sourceHandle: k, target: TARGET[k] ?? k, targetHandle: 't', type: 'drop', className: on ? 'live' : taken.length ? 'taken' : '', data: { order: taken.join(', '), live: on }, markerEnd: arrow(on ? '#A77B43' : taken.length ? 'var(--ink-2)' : 'var(--line-2)'), focusable: false };
    });
    graph.edges.filter((e) => !e.conditional && real.includes(e.source) && real.includes(e.target)).forEach((e) => { const used = run.nodes[leaf(e.target)]?.runs; const a = POS[leaf(e.source)], z = POS[leaf(e.target)]; if (!a || !z) return; const down = a[0] === z[0], skip = down && z[1] - a[1] > 1; edges.push({ id: `${e.source}-${e.target}`, source: e.source, target: e.target, sourceHandle: skip ? 'sl' : down ? 'b' : 'r', targetHandle: down && !skip ? 't' : 'l', type: skip ? 'smoothstep' : 'straight', ...(skip && { pathOptions: { offset: 7, borderRadius: 3 } }), className: used ? 'taken' : '', markerEnd: arrow(used ? 'var(--ink-2)' : 'var(--line-2)'), focusable: false }); });
    return { nodes, edges };
  }, [graph, run, selected, onPick]);
  const box = useRef<HTMLDivElement>(null), w = useSize(box), { setViewport } = useReactFlow(); const full = RIGHT - LEFT, zoom = Math.max(0.5, Math.min(1.05, (w - 40) / full)); const [h, setH] = useState(0);
  useEffect(() => { if (w) setH(TALL * zoom + 58); setViewport({ x: Math.max(20, (w - full * zoom) / 2) - LEFT * zoom, y: 22, zoom }); }, [w, zoom, full, setViewport]);
  return <div ref={box} style={{ width: '100%', height: h || 400 }}><ReactFlow nodes={nodes} edges={edges} nodeTypes={nodeTypes} edgeTypes={edgeTypes} minZoom={0.4} maxZoom={1.4} panOnDrag={w < full * zoom} zoomOnScroll={false} zoomOnPinch={false} zoomOnDoubleClick={false} preventScrolling={false} nodesFocusable={false} aria-label="Workflow graph" /></div>;
}
/** The compiled LangGraph, coloured by a run's recorded events. Numbers on the lines are the order of the supervisor's decisions. */
export const AgentGraph = (p: { graph: Graph; run: RunState; selected?: string | null; onPick?: (id: string) => void }) => <ReactFlowProvider><Inner {...p} /></ReactFlowProvider>;
const TALL = TOP + 3 * CY + H + 14;
