import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Tooltip } from 'radix-ui';
import type { ReactNode } from 'react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { LikelihoodMatrix, Sum } from '../src/components/charts';
import { Confusion, F1Dots } from '../src/components/plots';
import { Feedback, Tabs } from '../src/components/ui';
import type { Bench, Risk } from '../src/types';
import History from '../src/views/History';
import { Notes } from '../src/views/Workspace';

const risk = (over: Partial<Risk> = {}): Risk => ({ clause_id: 'c-1', clause_type: 'Non-Compete', domain: 'x', severity_score: 7.5, severity: 'high', base_score: 6, factors: [{ name: 'a', delta: 1.5, detail: 'worldwide scope' }], confidence: 0.8, likelihood: 'likely', likelihood_basis: 'applies continuously', evidence: { quote: 'q', page: 2, char_start: 0, char_end: 1, status: 'exact', match_ratio: 1 }, reasoning: '', recommended_action: '', reasoning_source: 'rubric', rubric_version: '1.0', reviewer_override: null, ...over });
const wrap = (n: ReactNode, path = '/') => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><Tooltip.Provider><MemoryRouter initialEntries={[path]}><Feedback>{n}</Feedback></MemoryRouter></Tooltip.Provider></QueryClientProvider>);
const calls: { method: string; url: string; body: any }[] = []; let replies: Record<string, unknown> = {};
beforeEach(() => { calls.length = 0; replies = {}; vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} unobserve() {} }); vi.stubGlobal('fetch', vi.fn(async (url: string, init: RequestInit = {}) => { calls.push({ method: init.method ?? 'GET', url, body: init.body ? JSON.parse(String(init.body)) : undefined }); const k = Object.keys(replies).find((x) => url.startsWith(x)); return new Response(JSON.stringify(k ? replies[k] : []), { status: k ? 200 : 404 }); })); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe('risk pieces', () => {
  it('shows the arithmetic behind a score', () => { render(<Sum r={risk()} />); expect(screen.getByText('Worldwide scope')).toBeTruthy(); expect(screen.getByText('+1.5')).toBeTruthy(); expect(screen.getByText('7.5')).toBeTruthy(); });
  it('keeps severity and likelihood apart, and names clauses whose wording is silent', async () => { const pick = vi.fn(); wrap(<LikelihoodMatrix risks={[risk(), risk({ clause_id: 'c-2', clause_type: 'Insurance', likelihood: null })]} onPick={pick} />); await userEvent.click(screen.getByRole('button', { name: /non-compete, severity 7.5/i })); expect(pick).toHaveBeenCalledOnce(); expect(screen.getByText(/does not say for insurance/i)).toBeTruthy(); });
});
describe('model charts', () => {
  const run = { model: 'cuad-linear', per_category: [{ category: 'Insurance', f1: 0.65, precision: 0.5, recall: 0.8, annotations: 107 }] } as unknown as Bench;
  it('lists each category as a button with its sample size', async () => { const pick = vi.fn(); render(<F1Dots runs={[run]} order={['Insurance']} onPick={pick} picked="" />); await userEvent.click(screen.getByText('Insurance')); expect(pick).toHaveBeenCalledWith('Insurance'); expect(screen.getByText('107')).toBeTruthy(); });
  it('labels all four outcomes in words', () => { render(<Confusion tp={9} fp={1} fn={2} tn={8} />); ['found', 'missed', 'false alarm', 'rightly silent'].forEach((t) => expect(screen.getByText(t)).toBeTruthy()); });
});
describe('tabs', () => { it('moves with the arrow keys', async () => { const on = vi.fn(); render(<Tabs id="t" value="a" onChange={on} items={[['a', 'One'], ['b', 'Two']]} />); screen.getByRole('tab', { name: 'One' }).focus(); await userEvent.keyboard('{ArrowRight}'); expect(on).toHaveBeenCalledWith('b'); }); });
describe('notes', () => { it('saves a note against its clause and page', async () => { replies = { '/api/workflows/w1/notes': [] }; wrap(<Notes wf="w1" clause="c-1" page={3} />); await userEvent.click(await screen.findByRole('button', { name: /add a note/i })); expect((screen.getByRole('button', { name: 'Save note' }) as HTMLButtonElement).disabled).toBe(true); await userEvent.type(screen.getByLabelText('Note'), 'Ask finance'); await userEvent.click(screen.getByRole('button', { name: 'Save note' })); await waitFor(() => expect(calls.find((c) => c.method === 'POST')?.body).toEqual({ body: 'Ask finance', clause_id: 'c-1', page: 3 })); }); });
describe('history', () => {
  const wf = (id: string, status: string) => ({ id, filename: `${id}.pdf`, status, attempt: 1, created_at: '2026-01-01T00:00:00', finished_at: '2026-01-01T00:00:05', overall_risk_score: null, mock: true });
  it('filters runs by outcome', async () => { replies = { '/api/workflows': [wf('good', 'completed'), wf('bad', 'failed')] }; wrap(<History />); expect(await screen.findByText('good')).toBeTruthy(); await userEvent.type(screen.getByLabelText('Search file names'), 'bad'); expect(screen.queryByText('good')).toBeNull(); expect(screen.getByText('1 run')).toBeTruthy(); });
  it('says "not measured" instead of inventing a figure', async () => { replies = { '/api/observability': { reviews: { total: 1, success_rate: null, duration: { median_ms: null } }, steps: [], tools: [], model: { calls: 0, prompt_tokens: 0, completion_tokens: 0, token_source: null, cost_usd: null, tasks: [] }, quality: { invented_quote_rate: null, structured_output_valid_first_time: null, correction_rate: null, passages_proposed_by_language_model: 0, passages_not_in_document: 0, replies_needing_repair: 0, replies_unusable: 0, reviewer_corrections: 0, reviewer_decisions: 0 } } }; wrap(<History />, '/?tab=operations'); expect((await screen.findAllByText(/not measured/i)).length).toBeGreaterThanOrEqual(3); });
});
