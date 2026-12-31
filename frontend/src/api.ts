import type { Dataset, DsContract, DsRow, Evaluation, EvidenceMap, Graph, Health, Note, PendingReview, PortfolioRow, Report, RunEvent, Settings, Status, Workflow } from './types';

// The optional API key lives in sessionStorage only: never localStorage, never logged.
const KEY = 'lexigraph.apiKey';
export const getKey = () => { try { return sessionStorage.getItem(KEY) ?? ''; } catch { return ''; } };
export const setKey = (v: string) => { try { if (v) sessionStorage.setItem(KEY, v); else sessionStorage.removeItem(KEY); } catch { /* storage unavailable */ } };

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}
async function request(path: string, init: RequestInit = {}) {
  const headers = new Headers(init.headers); const k = getKey();
  if (k) headers.set('X-API-Key', k);
  let res: Response;
  try { res = await fetch(path, { ...init, headers }); } catch { throw new ApiError(0, 'The LexiGraph server is not responding. Check that it is still running, then try again.'); }
  if (!res.ok) {
    let msg = res.statusText;
    try { const j = await res.json(); msg = typeof j.detail === 'string' ? j.detail : JSON.stringify(j.detail ?? j); } catch { /* not JSON */ }
    throw new ApiError(res.status, msg);
  }
  return res;
}
const get = async <T,>(p: string): Promise<T> => (await request(p)).json();
const send = async <T,>(method: string, p: string, body?: unknown): Promise<T> => (await request(p, { method, headers: body === undefined ? {} : { 'Content-Type': 'application/json' }, body: body === undefined ? undefined : JSON.stringify(body) })).json();

export const api = {
  health: () => get<Health>('/api/health'),
  stats: () => get<any>('/api/stats'),
  agentStats: () => get<any[]>('/api/agent-stats'),
  portfolio: () => get<PortfolioRow[]>('/api/portfolio?limit=60'),
  settings: () => get<Settings>('/api/settings'),
  saveSettings: (d: unknown) => send<any>('PUT', '/api/settings', d),
  tools: () => get<any[]>('/api/tools'),
  workflows: (q = '') => get<Workflow[]>('/api/workflows' + q),
  workflow: (id: string) => get<Workflow>(`/api/workflows/${id}`),
  events: (id: string, after = 0) => get<{ status: Status; events: RunEvent[] }>(`/api/workflows/${id}/events?after=${after}`),
  graph: (id: string) => get<Graph>(`/api/workflows/${id}/graph`),
  report: (id: string) => get<Report>(`/api/workflows/${id}/report`),
  evidence: (id: string) => get<EvidenceMap>(`/api/workflows/${id}/evidence`),
  review: (id: string) => get<PendingReview>(`/api/workflows/${id}/review`),
  submitReview: (id: string, d: unknown) => send<any>('POST', `/api/workflows/${id}/review`, d),
  retry: (id: string, mode: string) => send<any>('POST', `/api/workflows/${id}/retry?mode=${mode}`),
  remove: (id: string) => send<any>('DELETE', `/api/workflows/${id}`),
  compare: (a: string, b: string) => get<any>(`/api/compare?a=${a}&b=${b}`),
  cancel: (id: string) => send<{ status: string }>('POST', `/api/workflows/${id}/cancel`),
  notes: (id: string) => get<Note[]>(`/api/workflows/${id}/notes`),
  addNote: (id: string, d: { body: string; clause_id?: string; page?: number }) => send<Note>('POST', `/api/workflows/${id}/notes`, d),
  removeNote: (id: string, n: number) => send<any>('DELETE', `/api/workflows/${id}/notes/${n}`),
  audit: (before?: number) => get<{ id: number; ts: string; actor: string; action: string; target: string; detail: Record<string, any> }[]>(`/api/audit?limit=60${before ? `&before=${before}` : ''}`),
  operations: () => get<any>('/api/observability'),
  dataset: () => get<Dataset>('/api/dataset'),
  category: (name: string) => get<{ examples: { id: string; contract: string; text: string }[]; total: number }>(`/api/dataset/categories/${encodeURIComponent(name)}`),
  dsContracts: (q: string) => get<{ available: boolean; total: number; items: DsRow[] }>(`/api/dataset/contracts?${q}`),
  dsContract: (id: number, start: number) => get<DsContract>(`/api/dataset/contracts/${id}?start=${start}&length=9000`),
  evaluation: () => get<Evaluation>('/api/evaluation'),
  evalErrors: (model: string, split: string, category: string) => get<{ missed: { contract: string; text: string; best_score: number }[]; false_alarms: { contract: string; text: string; score: number }[] }>(`/api/evaluation/${model}/${split}/errors?category=${encodeURIComponent(category)}`),
  retryBatch: (id: string) => send<{ retried: string[] }>('POST', `/api/batches/${id}/retry`),
  batches: () => get<any[]>('/api/batches'),
  clauseTypes: () => get<{ name: string }[]>('/api/clause-types'),
  legacyList: () => get<any[]>('/api/legacy-reports'),
  legacy: (id: string) => get<any>(`/api/legacy-reports/${id}`),
  upload: async (file: File) => { const fd = new FormData(); fd.append('file', file); return (await request('/api/workflows', { method: 'POST', body: fd })).json() as Promise<{ id: string }>; },
  uploadBatch: async (files: File[]) => { const fd = new FormData(); files.forEach((f) => fd.append('files', f)); fd.append('name', `Batch of ${files.length}`); return (await request('/api/batches', { method: 'POST', body: fd })).json() as Promise<{ batch_id: string; accepted: { id: string }[]; rejected: { filename: string; reason: string }[] }>; },
  blobUrl: async (path: string) => URL.createObjectURL(await (await request(path)).blob()),
  download: async (path: string, name: string) => {
    const url = await api.blobUrl(path); const a = Object.assign(document.createElement('a'), { href: url, download: name });
    document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(url), 4000);
  },
};
