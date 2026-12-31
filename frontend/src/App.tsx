import { motion } from 'motion/react';
import { lazy, Suspense, useEffect, type ReactNode } from 'react';
import { Link, Navigate, NavLink, Route, Routes, useLocation, useNavigate } from 'react-router-dom';
import { useUpload } from './components/Upload';
import { Icon, Loading, Mark, Menu, MenuItem, OUT } from './components/ui';
import { useHealth, usePortfolio, useTheme } from './hooks';

const Landing = lazy(() => import('./views/Landing')), Dashboard = lazy(() => import('./views/Dashboard')), Workspace = lazy(() => import('./views/Workspace')), Observatory = lazy(() => import('./views/Observatory')), RiskView = lazy(() => import('./views/RiskView')), Review = lazy(() => import('./views/Review')), Compare = lazy(() => import('./views/Compare')), Dataset = lazy(() => import('./views/Dataset')), Models = lazy(() => import('./views/Models')), History = lazy(() => import('./views/History')), Settings = lazy(() => import('./views/Settings'));
const Queue = lazy(() => import('./views/Lists').then((m) => ({ default: m.Queue }))), Reports = lazy(() => import('./views/Lists').then((m) => ({ default: m.Reports }))), Legacy = lazy(() => import('./views/Lists').then((m) => ({ default: m.Legacy })));

const NAV: [string, string, string][] = [['/dashboard', 'Contracts', 'grid'], ['/review', 'Decisions', 'check'], ['/reports', 'Reports', 'doc'], ['/compare', 'Compare', 'compare'], ['/history', 'History', 'clock'], ['/dataset', 'Dataset', 'book'], ['/models', 'Models', 'gauge'], ['/settings', 'Settings', 'sliders']];

function Shell({ children }: { children: ReactNode }) {
  const loc = useLocation(), nav = useNavigate(), upload = useUpload(), health = useHealth(); const [theme, flip] = useTheme();
  const waiting = usePortfolio().data?.filter((w) => w.status === 'awaiting_review').length ?? 0;
  const is = (p: string) => loc.pathname.startsWith(p) || (p === '/dashboard' && loc.pathname.startsWith('/w/'));
  const engine = health && (health.mock ? 'Offline rules engine. No language model connected.' : `${health.provider}, ${health.model}`);
  return <div className="shell">
    <a className="skip" href="#content" onClick={(e) => { e.preventDefault(); document.getElementById('content')?.focus(); }}>Skip to content</a>
    <aside className="rail"><Link to="/" className="brand" aria-label="LexiGraph home"><Mark />LexiGraph</Link>
      <button className="btn primary" style={{ marginTop: 28 }} onClick={upload}><Icon n="plus" s={16} />Analyse a contract</button>
      <nav aria-label="Main">{NAV.map(([p, t, i]) => <NavLink key={p} to={p} className={is(p) ? 'active' : ''} aria-current={is(p) ? 'page' : undefined}>{is(p) && <motion.span layoutId="rail" className="pill" transition={{ duration: 0.24, ease: OUT }} />}<Icon n={i} /><span>{t}</span>{p === '/review' && waiting > 0 && <span className="count" aria-label={`${waiting} waiting`}>{waiting}</span>}</NavLink>)}</nav>
      <div className="rail-foot"><button className="btn sm" onClick={flip}><Icon n={theme === 'dark' ? 'sun' : 'moon'} s={15} />{theme === 'dark' ? 'Light theme' : 'Dark theme'}</button>
        <div className="engine"><b>Engine</b>{engine ?? 'Connecting'}</div><div>AI-generated analysis for a qualified lawyer to review. Not legal advice.</div></div></aside>
    <div className="content"><div className="topbar"><Link to="/" className="brand"><Mark />LexiGraph</Link><div className="row" style={{ gap: 8 }}><button className="btn sm" onClick={upload}><Icon n="plus" s={15} />Analyse</button><Menu trigger={<button className="btn sm icon" aria-label="Menu"><Icon n="menu" /></button>}>{NAV.map(([p, t, i]) => <MenuItem key={p} onSelect={() => nav(p)}><Icon n={i} s={16} />{t}</MenuItem>)}<MenuItem onSelect={flip}><Icon n="moon" s={16} />Switch theme</MenuItem></Menu></div></div>
      {health?.mock && <div className="strip-note">{engine}</div>}
      <motion.main id="content" tabIndex={-1} key={loc.pathname} initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ duration: 0.3, ease: OUT }} style={{ outline: 'none' }}><Suspense fallback={<div className="page"><Loading /></div>}>{children}</Suspense></motion.main></div></div>;
}
export default function App() {
  const { pathname } = useLocation(); useEffect(() => { window.scrollTo(0, 0); }, [pathname]);
  if (pathname === '/') return <Suspense fallback={null}><Landing /></Suspense>;
  return <Shell><Routes>
    <Route path="/dashboard" element={<Dashboard />} /><Route path="/w/:id" element={<Workspace />} /><Route path="/w/:id/observatory" element={<Observatory />} /><Route path="/w/:id/risk" element={<RiskView />} /><Route path="/w/:id/review" element={<Review />} />
    <Route path="/review" element={<Queue />} /><Route path="/reports" element={<Reports />} /><Route path="/legacy/:id" element={<Legacy />} /><Route path="/compare" element={<Compare />} /><Route path="/dataset" element={<Dataset />} /><Route path="/library" element={<Navigate to="/dataset" replace />} /><Route path="/models" element={<Models />} /><Route path="/history" element={<History />} /><Route path="/settings" element={<Settings />} />
    <Route path="*" element={<div className="page"><div className="empty"><h2>There is no page here</h2><p className="soft">The link may be old, or the contract may have been deleted.</p><Link className="btn" to="/dashboard">Go to contracts</Link></div></div>} />
  </Routes></Shell>;
}
