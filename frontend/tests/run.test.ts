import { describe, expect, it } from 'vitest';
import eventsFile from '../src/sample/services_agreement.events.json';
import { bandOf, clauseName, ms, overall } from '../src/lib';
import { runAt, say, spans } from '../src/run';
import type { RunEvent } from '../src/types';
import { nice } from '../src/views/Dataset';

const events = (eventsFile as unknown as { events: RunEvent[] }).events;
const ev = (id: number, type: string, node: string, sec: number, data = {}): RunEvent => ({ id, type, node, ts: new Date(sec * 1000).toISOString(), data });

describe('rebuilding a run from its events', () => {
  it('ends with every started step finished', () => { const s = runAt(events); expect(s.over).toBe(true); expect(Object.values(s.nodes).some((n) => n.status === 'running')).toBe(false); expect(s.routes.length).toBeGreaterThan(5); });
  it('shows both readers working at the same time at some point', () => { expect(events.some((_, i) => { const s = runAt(events, i + 1); return s.nodes.cuad_model?.status === 'running' && s.nodes.language_model?.status === 'running'; })).toBe(true); });
  it('shows a pause and clears it after the decision', () => { const e = [ev(1, 'workflow_started', 'runner', 0), ev(2, 'interrupt', 'human_review', 1), ev(3, 'workflow_resumed', 'runner', 100), ev(4, 'review_action', 'human_review', 100)]; expect(runAt(e, 2).paused).toBe(true); expect(runAt(e).paused).toBe(false); });
  it('leaves waiting for a person out of the time scale', () => { const e = [ev(1, 'workflow_started', 'runner', 0), ev(2, 'interrupt', 'human_review', 1), ev(3, 'workflow_resumed', 'runner', 3601), ev(4, 'node_started', 'report', 3601), ev(5, 'node_completed', 'report', 3602, { duration_ms: 1000 })]; const { list, total } = spans(e); expect(total).toBe(2000); expect(list.find((s) => s.human)!.ms).toBe(3_600_000); });
  it('says a cancelled run was cancelled', () => { const e = ev(1, 'workflow_cancelled', 'runner', 0); expect(say(e)).toMatch(/cancelled/i); expect(runAt([e]).over).toBe(true); });
});
describe('scores and names', () => {
  it('uses the rubric’s bands', () => { expect([3.9, 4, 6.5, 8.5].map(bandOf)).toEqual(['low', 'medium', 'high', 'critical']); });
  it('adds up like the backend', () => { expect(overall([8, 6, 4], 0.5).total).toBeCloseTo(0.5 * 8 + 0.5 * 6 + 0.5); expect(overall([], 0.6).total).toBe(0.6); expect(overall([10, 10], 1.5).total).toBe(10); });
  it('writes labels the way a lawyer would', () => { expect(clauseName('Rofr/Rofo/Rofn')).toBe('Right of first refusal or offer'); expect(clauseName('Cap On Liability')).toBe('Cap on liability'); expect(ms(0.2)).toBe('<1 ms'); });
  it('makes dataset file names readable', () => { expect(nice('LIMEENERGYCO_09_09_1999-EX-10-DISTRIBUTOR AGREEMENT')).toBe('LIMEENERGYCO, distributor agreement'); expect(nice('plain name')).toBe('plain name'); });
});
