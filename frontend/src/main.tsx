import '@fontsource-variable/instrument-sans/wght.css';
import '@fontsource-variable/newsreader/standard.css';
import '@fontsource/instrument-serif/latin-400.css';
import '@fontsource/ibm-plex-mono/latin-400.css';
import './styles/tokens.css';
import './styles/base.css';
import './styles/app.css';
import './styles/landing.css';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MotionConfig } from 'motion/react';
import { Tooltip } from 'radix-ui';
import { createRoot } from 'react-dom/client';
import { HashRouter } from 'react-router-dom';
import App from './App';
import { ApiError } from './api';
import { UploadHost } from './components/Upload';
import { Feedback } from './components/ui';

const saved = (() => { try { return localStorage.getItem('lexigraph.theme'); } catch { return null; } })();
document.documentElement.dataset.theme = saved === 'dark' || saved === 'light' ? saved : matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
const qc = new QueryClient({ defaultOptions: { queries: { retry: (n, e) => n < 1 && !(e instanceof ApiError && e.status >= 400 && e.status < 500), refetchOnWindowFocus: false, staleTime: 2000 } } });
createRoot(document.getElementById('root')!).render(
  <QueryClientProvider client={qc}><MotionConfig reducedMotion="user"><Tooltip.Provider delayDuration={350} skipDelayDuration={400}><HashRouter><Feedback><UploadHost><App /></UploadHost></Feedback></HashRouter></Tooltip.Provider></MotionConfig></QueryClientProvider>);
