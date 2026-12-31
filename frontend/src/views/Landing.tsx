import { AnimatePresence, motion, useInView, useMotionValueEvent, useScroll, useSpring, useTransform } from 'motion/react';
import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { AgentGraph } from '../components/AgentGraph';
import { Player, useReplay } from '../components/Replay';
import { SamplePage, type Stage, sample, sampleRisks } from '../components/SamplePage';
import { Sum } from '../components/charts';
import { Dropzone } from '../components/Upload';
import { Icon, Mark, OUT, Sev } from '../components/ui';
import { useLeader, useTheme, useTitle } from '../hooks';
import { BANDS, bandOf, cap, clauseName, inText, overall, score } from '../lib';
import { runAt } from '../run';
import type { Conflict, EvidenceMap, Graph, Risk, RunEvent } from '../types';
import conflicting from '../sample/conflicting_terms.report.json';
import evidence from '../sample/services_agreement.evidence.json';
import eventsFile from '../sample/services_agreement.events.json';
import graphFile from '../sample/services_agreement.graph.json';
import page2 from '../sample/services_agreement.2.webp';
import shot from '../sample/workspace.webp';
import benchmark from '../sample/benchmark.json';
import { ArtCategories, ArtTwoReaders } from '../components/Art';

const EVENTS = (eventsFile as unknown as { events: RunEvent[] }).events, GRAPH = graphFile as unknown as Graph, CONFLICTS = conflicting.conflicts as unknown as Conflict[], EV = evidence as unknown as EvidenceMap;

export default function Landing() {
  useTitle(''); const [theme, flip] = useTheme(); const { scrollY } = useScroll(); const [stuck, setStuck] = useState(false); useMotionValueEvent(scrollY, 'change', (v) => setStuck(v > 12));
  const to = (id: string) => (e: React.MouseEvent) => { e.preventDefault(); document.getElementById(id)?.scrollIntoView({ behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' }); };
  return <div className="landing"><a className="skip" href="#start" onClick={to('hero')}>Skip to content</a>
    <header className={`l-top ${stuck ? 'stuck' : ''}`}><Link to="/" className="brand" aria-label="LexiGraph"><Mark />LexiGraph</Link><nav aria-label="On this page">{[['how', 'How it works'], ['taught', 'What it learned from'], ['risk', 'Risk scores'], ['evidence', 'Evidence'], ['decide', 'Your decision']].map(([id, t]) => <a key={id} href={`#${id}`} onClick={to(id)}>{t}</a>)}</nav><div className="row" style={{ gap: 8 }}><button className="btn quiet icon" onClick={flip} aria-label={theme === 'dark' ? 'Use light theme' : 'Use dark theme'}><Icon n={theme === 'dark' ? 'sun' : 'moon'} /></button><Link className="btn" to="/dashboard">Open contracts</Link></div></header>
    <main><Hero /><Problem /><System /><Steps /><Shot /><Taught /><RiskSection /><EvidenceSection /><Decide /><Start /></main>
    <footer className="l-foot"><span className="brand"><Mark s={18} />LexiGraph</span><p>AI-generated analysis for a qualified lawyer to review. Not legal advice. The examples on this page come from real runs on two synthetic sample agreements, using the offline rules engine.</p></footer></div>;
}

function Hero() {
  const box = useRef<HTMLElement>(null), win = useRef<HTMLDivElement>(null), list = useRef<HTMLUListElement>(null); const four = sampleRisks.slice(0, 4); const [id, setId] = useState(four[0].clause_id); const [shift, setShift] = useState(0);
  const y = useSpring(0, { stiffness: 190, damping: 30, mass: 0.9 }); useEffect(() => { y.set(shift); }, [shift, y]);
  useEffect(() => { const f = () => { const w = win.current, m = w?.querySelector<HTMLElement>(`[data-mk="${id}"]`), s = w?.querySelector<HTMLElement>('.sp'); if (!w || !m || !s) return; const top = m.getBoundingClientRect().top - s.getBoundingClientRect().top; const want = Math.max(0, Math.min(s.offsetHeight - w.clientHeight, top - w.clientHeight * 0.34)); const cuts = [...s.querySelectorAll<HTMLElement>('section')].map((n) => (n.offsetTop < 60 ? 0 : n.offsetTop - 14)); setShift(-cuts.reduce((b, c) => (Math.abs(c - want) < Math.abs(b - want) && top - c < w.clientHeight * 0.7 ? c : b), 0)); }; f(); document.fonts?.ready.then(f); window.addEventListener('resize', f); return () => window.removeEventListener('resize', f); }, [id]);
  const lead = useLeader(box, () => list.current?.querySelector('[aria-pressed="true"]'), () => win.current?.querySelector('.mk.on'), true);
  return <section className="hero" id="hero" ref={box}><div className="hero-l"><h1>Clarity in every clause.</h1><p className="lede">An intelligent multi-agent platform for contract analysis, evidence-backed risk assessment and negotiation intelligence.</p>
    <div className="row wrap" style={{ marginTop: 28 }}><Link className="btn primary lg" to="/dashboard">Analyse a contract</Link></div>
    <ul className="hero-f" ref={list} aria-label="Findings in the sample agreement">{four.map((r) => <li key={r.clause_id}><button aria-pressed={r.clause_id === id} onClick={() => setId(r.clause_id)} onMouseEnter={() => setId(r.clause_id)} onFocus={() => setId(r.clause_id)}>{r.clause_id === id && <motion.span layoutId="hero-sel" className="sel" transition={{ duration: 0.26, ease: OUT }} />}<span>{clauseName(r.clause_type)}</span><Sev s={r.severity}>{score(r.severity_score)} {cap(r.severity)}</Sev></button></li>)}</ul></div>
    <motion.div className="hero-r" ref={win} initial={{ y: 48, opacity: 0 }} animate={{ y: 0, opacity: 1 }} transition={{ duration: 0.7, ease: OUT }}><motion.div style={{ y }}><SamplePage stage="select" active={id} onPick={(k) => { if (four.some((r) => r.clause_id === k)) setId(k); }} /></motion.div></motion.div>
    <svg className="leader hide-sm" aria-hidden><path ref={lead.path} /><circle ref={lead.dot} r="0" /></svg></section>;
}

const Figure = ({ t }: { t: string }) => <>{t.split(/((?:thirty|sixty|ninety) \(\d+\) days)/).map((s, i) => (i % 2 ? <mark key={i}>{s}</mark> : s))}</>;
function Clash({ x }: { x: Conflict }) {
  const ref = useRef<HTMLDivElement>(null); const { scrollYProgress } = useScroll({ target: ref, offset: ['start 0.85', 'center 0.55'] }); const len = useTransform(scrollYProgress, [0, 1], [0, 1], { clamp: true });
  return <div className="clash" ref={ref}><blockquote>{<Figure t={x.passages![0].quote} />}</blockquote><motion.i aria-hidden style={{ scaleX: len }} /><blockquote>{<Figure t={x.passages![1].quote} />}</blockquote><p>{x.explanation}</p></div>;
}
const Problem = () => <section className="sec"><div className="sec-h"><h2>Pay in thirty days. Or sixty. This contract says both.</h2><p>Contracts are written by several people over several drafts. The dangerous parts are rarely hidden. They are far apart, and nobody holds the whole document in mind at once.</p></div>{CONFLICTS.map((x) => <Clash key={x.id} x={x} />)}</section>;

function System() {
  const ref = useRef<HTMLDivElement>(null), seen = useInView(ref, { once: true, amount: 0.5 }), r = useReplay(EVENTS, 380), started = useRef(false); const [pick, setPick] = useState<string | null>(null);
  useEffect(() => { if (seen && !started.current && !matchMedia('(prefers-reduced-motion: reduce)').matches) { started.current = true; r.toggle(); } }, [seen]); // eslint-disable-line
  return <section className="band graphite" data-theme="dark"><div className="sec"><div className="sec-h"><h2>A supervisor that shows its reasoning.</h2><p>Each specialist does one job and hands its work back. The supervisor reads the result, picks the next step and writes down why. This is a recording of a real run, event by event.</p></div><div ref={ref} className="canvas"><AgentGraph graph={GRAPH} run={runAt(EVENTS, r.pos)} selected={pick} onPick={setPick} /></div><Player events={EVENTS} r={r} /></div></section>;
}

const STEPS: { stage: Stage; t: string; d: string }[] = [
  { stage: 'read', t: 'Read and scan', d: 'Every paragraph is extracted and numbered, with OCR for scanned pages. The text is checked for hidden instructions before any model sees it.' },
  { stage: 'classify', t: 'Find the clauses', d: 'Two readers work apart: a model trained on contracts that lawyers marked up, and the language model you choose. Each looks for 41 kinds of clause and must point to the exact words.' },
  { stage: 'rate', t: 'Rate the risk', d: 'A fixed rubric scores each clause. At the same time, other agents look for missing protections and contradictions.' },
  { stage: 'verify', t: 'Check the work', d: 'A separate agent goes back to the page and re-checks every quote, number and score. Unsupported findings are removed.' },
  { stage: 'report', t: 'Say what matters first', d: 'The report ranks what to act on and drafts wording for counsel, once a person has settled anything uncertain.' }];
function Steps() {
  const [i, setI] = useState(0); const refs = useRef<(HTMLLIElement | null)[]>([]);
  useEffect(() => { const io = new IntersectionObserver((es) => es.forEach((e) => { if (e.isIntersecting) setI(refs.current.indexOf(e.target as HTMLLIElement)); }), { rootMargin: '-45% 0px -45% 0px' }); refs.current.forEach((r) => r && io.observe(r)); return () => io.disconnect(); }, []);
  return <section className="sec" id="how"><div className="steps"><div className="steps-l"><h2>From a PDF to the four things that matter.</h2><ol>{STEPS.map((s, n) => <li key={s.stage} ref={(el) => { refs.current[n] = el; }} className={n === i ? 'on' : ''}><h3><span>{n + 1}</span>{s.t}</h3><p>{s.d}</p></li>)}</ol></div><div className="steps-r"><div className="steps-page"><SamplePage stage={STEPS[i].stage} /></div></div></div></section>;
}
const Shot = () => <section className="band stone"><figure className="shot"><img src={shot} width={1600} height={1000} loading="lazy" alt="The LexiGraph workspace: clauses by page on the left, the contract with a marked passage in the middle, and the matching finding on the right, joined by a line." /><figcaption>Choose a finding and the contract opens at the sentence behind it.</figcaption></figure></section>;

/** The figures come from the benchmark files, through scripts/record_samples.py. */
function Taught() {
  const order = ['cuad-linear'], test = benchmark.filter((b) => b.split === 'test'), b = (test.length ? test : benchmark).sort((x, y) => order.indexOf(y.model) - order.indexOf(x.model))[0]; const found = new Set(sample.clauses.flatMap((c) => c.clause_types)).size; const p = (n: number) => `${Math.round(n * 100)}%`; const top = b.best.filter((x) => x.annotations >= 40);
  return <section className="sec" id="taught"><div className="sec-h"><h2>Taught by lawyers. Tested on contracts it had never seen.</h2><p>The local model learned from CUAD, a public set of commercial contracts in which lawyers marked 13,823 passages. It runs on your own computer. A language model reads the same contract separately, and LexiGraph shows which of them found what.</p></div>
    <div className="taught"><figure><ArtTwoReaders /><figcaption>Two readers, one page. Agreement is recorded, and so is disagreement.</figcaption></figure><figure><ArtCategories found={found} /><figcaption>{found} of the 41 kinds of clause turn up in the sample agreement.</figcaption></figure></div>
    <div className="facts-row"><dl className="facts"><div><dt>{p(b.precision)}</dt><dd>of the passages it flags are right</dd></div><div><dt>{p(b.recall)}</dt><dd>of the passages lawyers marked are found</dd></div><div><dt>{b.contracts}</dt><dd>{b.split === 'test' ? 'test contracts, kept apart until the end' : 'validation contracts'}</dd></div></dl><p className="honest">It is strong on {inText(top[0].category)} and {inText(top[1].category)}, and weak on rare clauses. <Link to="/models">See every category, good and bad</Link></p></div></section>;
}
function RiskSection() {
  const [r, setR] = useState<Risk>(sampleRisks.find((x) => x.clause_type === 'Non-Compete')!); const seen = new Map<number, number>();
  return <section className="sec" id="risk"><div className="sec-h"><h2>Every score can be taken apart.</h2><p>Severity comes from a published rubric, not a model’s mood. The same words always get the same number. Confidence is kept separate, so a doubtful finding is never dressed up as a certain one.</p></div>
    <div className="plot" role="group" aria-label="Findings in the sample agreement by severity"><div className="plot-b">{BANDS.map((b) => <span key={b.key} style={{ left: `${b.from * 10}%`, width: `${(b.to - b.from) * 10}%` }}><Sev s={b.key} /></span>)}</div>{sampleRisks.map((x) => { const n = seen.get(x.severity_score) ?? 0; seen.set(x.severity_score, n + 1); const on = x === r; return <button key={x.clause_id + x.clause_type} className={`pt sev-${x.severity} ${on ? 'on' : ''}`} style={{ left: `${x.severity_score * 10}%`, bottom: 34 + n * 25 }} aria-pressed={on} aria-label={`${clauseName(x.clause_type)}, ${score(x.severity_score)}`} onClick={() => setR(x)} onMouseEnter={() => setR(x)} />; })}<div className="plot-a" aria-hidden>{[0, 2, 4, 6, 8, 10].map((v) => <span key={v} style={{ left: `${v * 10}%` }}>{v}</span>)}</div></div>
    <AnimatePresence mode="wait" initial={false}><motion.div key={r.clause_id + r.clause_type} className="apart" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0, transition: { duration: 0.08 } }} transition={{ duration: 0.2 }}><div><h3>{clauseName(r.clause_type)}</h3><blockquote className="quote">{r.evidence.quote}</blockquote></div><Sum r={r} /></motion.div></AnimatePresence></section>;
}
function EvidenceSection() {
  const non = sampleRisks.find((x) => x.clause_type === 'Non-Compete')!, spot = EV.items[non.clause_id], checks = Object.values(sample.verification.checked).reduce((a, b) => a + b, 0), exact = sample.clauses.filter((c) => c.evidence.status === 'exact').length;
  return <section className="sec" id="evidence"><div className="evi"><div className="crop"><div><img src={page2} alt="Page 2 of the sample agreement with the non-compete clause marked" loading="lazy" />{spot.boxes.map((b, i) => <motion.i key={i} initial={{ scaleX: 0 }} whileInView={{ scaleX: 1 }} viewport={{ once: true, amount: 1 }} transition={{ duration: 0.45, delay: 0.15 + i * 0.3, ease: OUT }} style={{ left: `${b.x * 100}%`, top: `${b.y * 100}%`, width: `${b.w * 100}%`, height: `${b.h * 100}%` }} />)}</div></div>
    <div><h2>No quote, no finding.</h2><p className="lede">Before you see a finding, its words are looked up in the page they are said to come from. If they are not there, the finding is thrown away.</p><dl className="facts"><div><dt>{exact} of {sample.clauses.length}</dt><dd>clauses in this sample matched word for word</dd></div><div><dt>{checks}</dt><dd>separate checks before the report was written</dd></div></dl></div></div></section>;
}
function Decide() {
  const five = sampleRisks.slice(0, 6); const [out, setOut] = useState<string[]>([]); const k = (r: Risk) => r.clause_id + r.clause_type; const o = overall(sampleRisks.filter((r) => !out.includes(k(r))).map((r) => r.severity_score), sample.overall_risk_missing_adder); const b = bandOf(o.total);
  return <section className="band stone" id="decide"><div className="sec decide-l"><div><h2>You have the last word.</h2><p className="lede">When evidence is weak, clauses contradict or a risk is critical, the run stops and waits. Approve, correct or reject, and it carries on from the same point. Try it: reject a finding and the score is worked out again.</p><div className="total"><AnimatePresence mode="popLayout" initial={false}><motion.b key={o.total.toFixed(1)} className={`sev-${b}`} initial={{ y: 14, opacity: 0 }} animate={{ y: 0, opacity: 1 }} exit={{ y: -8, opacity: 0, transition: { duration: 0.1 } }} transition={{ duration: 0.26, ease: OUT }}>{o.total.toFixed(1)}</motion.b></AnimatePresence><span aria-live="polite"><Sev s={b} />Overall risk of the sample agreement</span></div></div>
    <ul className="votes">{five.map((r) => { const off = out.includes(k(r)); return <li key={k(r)} className={off ? 'off' : ''}><div><b>{clauseName(r.clause_type)}</b><span>{r.reasoning.split('rubric: ')[1]?.replace(/^./, (c) => c.toUpperCase()).replace('No aggravating or mitigating wording was detected.', 'Standard starting score for this clause type.')}</span></div><Sev s={r.severity}>{score(r.severity_score)}</Sev><button className="btn sm" aria-pressed={off} onClick={() => setOut((l) => (off ? l.filter((x) => x !== k(r)) : [...l, k(r)]))}>{off ? 'Rejected' : 'Reject'}</button></li>; })}</ul></div></section>;
}
const Start = () => <section className="band forest" data-theme="dark" id="start"><div className="sec start"><h2>Read your next contract with the evidence beside it.</h2><Dropzone /></div></section>;
