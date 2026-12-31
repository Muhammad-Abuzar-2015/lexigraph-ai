import { useQueryClient } from '@tanstack/react-query';
import { createContext, type ReactNode, useCallback, useContext, useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { api } from '../api';
import { useHealth } from '../hooks';
import { plural } from '../lib';
import { Dialog, Icon, useFeedback } from './ui';

const Ctx = createContext<() => void>(() => {});
export const useUpload = () => useContext(Ctx);

export function useStart() {
  const nav = useNavigate(), qc = useQueryClient(), { toast } = useFeedback(); const [busy, setBusy] = useState('');
  const start = useCallback(async (all: File[]) => {
    const files = all.filter((f) => /\.pdf$/i.test(f.name));
    if (!files.length) { toast('LexiGraph reads PDF files. Export the contract as a PDF and try again.', true); return false; }
    setBusy(`Uploading ${plural(files.length, 'file')}`);
    try {
      if (files.length === 1) { const r = await api.upload(files[0]); nav(`/w/${r.id}`); }
      else { const r = await api.uploadBatch(files); r.rejected.forEach((x) => toast(`${x.filename}: ${x.reason}`, true)); if (r.accepted.length) toast(`Analysing ${plural(r.accepted.length, 'contract')}`); nav('/dashboard'); }
      qc.invalidateQueries(); return true;
    } catch (e) { toast((e as Error).message, true); return false; } finally { setBusy(''); }
  }, [nav, qc, toast]);
  return { start, busy };
}
export function Dropzone({ onDone }: { onDone?: () => void }) {
  const { start, busy } = useStart(); const [over, setOver] = useState(false); const health = useHealth();
  const go = async (f: FileList | null) => { if (f?.length && (await start([...f]))) onDone?.(); };
  return <div><label className={`dropzone ${over ? 'over' : ''}`} onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)} onDrop={(e) => { e.preventDefault(); e.stopPropagation(); setOver(false); go(e.dataTransfer.files); }}>
    <input className="sr" type="file" accept="application/pdf,.pdf" multiple disabled={!!busy} onChange={(e) => { go(e.target.files); e.target.value = ''; }} />
    <Icon n="up" s={26} /><b style={{ fontWeight: 600 }}>{busy || 'Drop a contract here, or choose a PDF'}</b><span className="sm soft">Up to 20 MB each. Choose several to analyse them as a batch.</span></label>
    {health && <p className="hint" style={{ marginTop: 12, color: 'inherit', opacity: 0.8 }}>{health.mock ? 'Runs on this computer with the offline rules engine. The file is not sent anywhere.' : `The contract’s text will be sent to ${health.provider} (${health.model}). Only upload documents you may share with that provider.`}</p>}</div>;
}
export function UploadHost({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(false); const { start } = useStart(); const ref = useRef(start); ref.current = start;
  useEffect(() => { // a PDF can be dropped anywhere in the app
    const over = (e: DragEvent) => { if (e.dataTransfer?.types.includes('Files')) e.preventDefault(); };
    const drop = (e: DragEvent) => { if (e.dataTransfer?.files.length) { e.preventDefault(); ref.current([...e.dataTransfer.files]); } };
    window.addEventListener('dragover', over); window.addEventListener('drop', drop); return () => { window.removeEventListener('dragover', over); window.removeEventListener('drop', drop); };
  }, []);
  return <Ctx.Provider value={useCallback(() => setOpen(true), [])}>{children}<Dialog open={open} onClose={() => setOpen(false)} title="Analyse a contract"><Dropzone onDone={() => setOpen(false)} /></Dialog></Ctx.Provider>;
}
