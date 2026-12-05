// Page 04: run the real engine on the sample or on your own three CSV files, with live progress.
import { useEffect, useRef, useState } from 'react';
import { fetchRun, startRun } from '../api.js';
import { PAGES } from '../constants.js';
import { thousands } from '../format.js';
import { useIntro } from '../motion.js';

const SLOTS = [
  { key: 'bonds', file: 'bonds.csv', about: 'Term sheets: coupon, maturity, rating, sector, seniority, issue size' },
  { key: 'trades', file: 'trades.csv', about: 'Every trade: date, bond, clean price, quantity' },
  { key: 'riskfree_curve', file: 'riskfree_curve.csv', about: 'Government zero rates by date and maturity' },
];
const MARQUEE = ['BONDS.CSV', 'TRADES.CSV', 'RISKFREE_CURVE.CSV', 'YOUR DATA'];
const RING = 2 * Math.PI * 120; // circumference of the progress ring

function StepTitle({ n, title, note }) {
  return (
    <span style={{ display: 'flex', gap: 14, alignItems: 'baseline' }}>
      <span className="huge blue" style={{ fontSize: 56, lineHeight: 0.8, fontStretch: '62%' }}>{n}</span>
      <span style={{ fontSize: 22, fontWeight: 800, fontStretch: '112%' }}>{title}</span>
      {note && <span className="tiny">{note}</span>}
    </span>
  );
}

function FileSlot({ index, slot, sample, file, locked, onPick, rows }) {
  const filled = sample || file;
  return (
    <label style={{ position: 'relative', display: 'flex', flexDirection: 'column', justifyContent: 'space-between', gap: 28, minHeight: 210, padding: 18,
      border: `1.5px ${filled ? 'solid' : 'dashed'} var(--ink)`, background: filled ? 'var(--ink)' : 'transparent', color: filled ? 'var(--paper)' : 'var(--ink)',
      cursor: sample || locked ? 'default' : 'pointer', transition: 'background .4s, color .4s' }}>
      {!sample && !locked && (
        <input type="file" accept=".csv,text/csv" aria-label={`Choose ${slot.file}`} onChange={(e) => onPick(e.target.files && e.target.files[0])}
          style={{ position: 'absolute', inset: 0, opacity: 0, cursor: 'pointer' }} />
      )}
      <div className="tiny" style={{ display: 'flex', justifyContent: 'space-between' }}>
        <span>0{index + 1}</span>
        <span>{sample ? 'SAMPLE' : file ? `✓ ${Math.max(1, Math.round(file.size / 1024))} KB` : 'DROP OR CLICK'}</span>
      </div>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
        <span style={{ fontSize: 26, fontWeight: 800, lineHeight: 0.95, fontStretch: '75%', wordBreak: 'break-all' }}>{file && !sample ? file.name : slot.file}</span>
        <span style={{ fontSize: 13, lineHeight: 1.4, opacity: 0.75 }}>{sample && rows ? `${thousands(rows)} rows · ` : ''}{slot.about}</span>
        <a href={`/api/sample/${slot.file}`} download onClick={(e) => e.stopPropagation()} className="tiny"
          style={{ color: filled ? 'var(--blue-light)' : 'var(--blue)', position: 'relative', zIndex: 1, alignSelf: 'flex-start' }}>↓ SAMPLE AS TEMPLATE</a>
      </div>
    </label>
  );
}

function StatusPanel({ job, error, elapsed, go }) {
  const phase = error ? 'error' : job ? job.phase : 'idle';
  const label = { idle: 'IDLE', running: 'RUNNING', done: 'COMPLETE', error: 'STOPPED' }[phase];

  return (
    <aside data-reveal="400" className="dark" style={{ gridColumn: '8 / span 5', padding: 28, minHeight: 760, display: 'flex', flexDirection: 'column', position: 'relative', overflow: 'hidden' }}>
      <div className="tiny" style={{ display: 'flex', justifyContent: 'space-between' }}><span>STATUS</span><span style={{ color: 'var(--blue-light)' }}>{label}</span></div>

      {phase === 'idle' && (
        <div style={{ flex: 1, display: 'flex', flexDirection: 'column', justifyContent: 'flex-end', gap: 20 }}>
          <span className="huge" style={{ fontSize: 120, lineHeight: 0.8, fontStretch: '62%', color: 'transparent', WebkitTextStroke: '1.5px var(--paper)' }}>READY<br />WHEN<br />YOU ARE</span>
          <span style={{ fontSize: 15, lineHeight: 1.5, opacity: 0.8 }}>
            The run checks your files, fits the curves and the model, replays history to calibrate the ranges, and refreshes every page. About a minute on the sample data.
          </span>
        </div>
      )}

      {phase === 'running' && (
        <>
          <div style={{ display: 'flex', justifyContent: 'center', marginTop: 24 }}>
            <div style={{ position: 'relative', width: 300, height: 300 }}>
              <svg className="spin" width="300" height="300" viewBox="0 0 300 300" style={{ position: 'absolute', inset: 0 }} aria-hidden="true">
                <circle cx="150" cy="150" r="144" fill="none" stroke="oklch(0.74 0.13 262 / 0.5)" strokeWidth="1.5" strokeDasharray="2 10" />
              </svg>
              <svg width="300" height="300" viewBox="0 0 300 300" style={{ position: 'absolute', inset: 0, transform: 'rotate(-90deg)' }} aria-hidden="true">
                <circle cx="150" cy="150" r="120" fill="none" stroke="oklch(1 0 0 / 0.1)" strokeWidth="14" />
                <circle cx="150" cy="150" r="120" fill="none" stroke="var(--blue-light)" strokeWidth="14" strokeDasharray={RING}
                  strokeDashoffset={RING * (1 - job.progress)} style={{ transition: 'stroke-dashoffset .5s linear' }} />
              </svg>
              <div style={{ position: 'absolute', inset: 0, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 6 }}
                role="status" aria-live="polite">
                <span className="huge" style={{ fontSize: 110, lineHeight: 0.8, fontStretch: '62%' }}>{Math.floor(job.progress * 100)}%</span>
                <span className="tiny">
                  {job.progress > 0.08 ? `ABOUT ${Math.max(1, Math.round((elapsed * (1 - job.progress)) / job.progress))}S LEFT` : 'STARTING'}
                </span>
              </div>
            </div>
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', marginTop: 28 }}>
            {job.stages.map((name, i) => {
              const done = i < job.stage;
              const now = i === job.stage;
              return (
                <div key={name} style={{ display: 'grid', gridTemplateColumns: '22px minmax(0,1fr) auto', gap: 10, alignItems: 'center', padding: '9px 0', borderBottom: '1px solid oklch(1 0 0 / 0.1)', fontSize: 14, opacity: done || now ? 1 : 0.35, transition: 'opacity .5s' }}>
                  <span style={{ width: 10, height: 10, background: done ? 'var(--blue-light)' : 'transparent', border: '1.5px solid var(--blue-light)' }} />
                  <span>{name}</span>
                  <span className="tiny" style={{ color: 'var(--blue-light)' }}>{done ? 'DONE' : now ? '···' : ''}</span>
                </div>
              );
            })}
          </div>
        </>
      )}

      {phase === 'done' && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 28, marginTop: 20 }}>
          <span className="huge" style={{ fontSize: 96, lineHeight: 0.8, fontStretch: '62%' }}>DONE.<br /><span style={{ color: 'var(--blue-light)' }}>{job.bonds_valued} BONDS</span></span>
          <span className="tiny">FINISHED IN {Math.round(elapsed)}S · {job.dataset === 'sample' ? 'SAMPLE DATA' : 'YOUR DATA'}</span>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
            <span className="label">Data check · {job.problem_count === 0 ? 'no problems found' : `${thousands(job.problem_count)} rows skipped`}</span>
            {job.problems.slice(0, 3).map((p) => (
              <div key={`${p.file}-${p.line}`} style={{ display: 'flex', flexDirection: 'column', gap: 4, padding: '10px 0', borderTop: '1px solid oklch(1 0 0 / 0.2)' }}>
                <span className="tiny" style={{ color: 'var(--blue-light)' }}>{p.file.toUpperCase()} · LINE {thousands(p.line)}</span>
                <span style={{ fontSize: 14, lineHeight: 1.35 }}>{p.reason}</span>
              </div>
            ))}
          </div>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8 }}>
            <a href="/api/download/valuations.csv" download className="dl solid"><span className="tiny">↓ DOWNLOAD</span><span>valuations.csv</span></a>
            <a href="/api/download/metrics.json" download className="dl ghost"><span className="tiny">↓ DOWNLOAD</span><span>metrics.json</span></a>
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
            <span className="label" style={{ marginBottom: 8 }}>All pages refreshed</span>
            {[0, 1, 2].map((i) => (
              <button key={i} onClick={() => go(i)} className="done-link">
                <span>0{i + 1} {PAGES[i]}</span><span>→</span>
              </button>
            ))}
          </div>
        </div>
      )}

      {phase === 'error' && (
        <div style={{ flex: 1, display: 'flex', flexDirection: 'column', justifyContent: 'flex-end', gap: 20 }}>
          <span className="huge" style={{ fontSize: 110, lineHeight: 0.8, fontStretch: '62%', color: 'var(--blue-light)' }}>COULD<br />NOT RUN</span>
          <span className="mono" style={{ fontSize: 13, lineHeight: 1.6, padding: 16, border: '1px solid oklch(1 0 0 / 0.25)' }}>{error || job.error}</span>
          <span style={{ fontSize: 15, lineHeight: 1.5, opacity: 0.8 }}>Nothing was changed: every page still shows the previous results. Fix the file and run again.</span>
        </div>
      )}
    </aside>
  );
}

export default function RunPage({ overview, go, onFinished }) {
  const ref = useRef(null);
  useIntro(ref, []);

  const [source, setSource] = useState('sample');
  const [files, setFiles] = useState({});
  const [asOf, setAsOf] = useState('');
  const [job, setJob] = useState(null);
  const [error, setError] = useState(null);
  const [startedAt, setStartedAt] = useState(null);
  const [now, setNow] = useState(Date.now());

  const running = job && job.phase === 'running';
  const ready = source === 'sample' || SLOTS.every((s) => files[s.key]);
  const elapsed = startedAt ? (now - startedAt) / 1000 : 0;

  // While a run is going, ask the API for its progress twice a second.
  useEffect(() => {
    if (!running) return undefined;
    const timer = setInterval(async () => {
      setNow(Date.now());
      try {
        const latest = await fetchRun(job.id);
        setJob(latest);
        if (latest.phase === 'done') onFinished();
      } catch (e) {
        setError(e.message);
      }
    }, 500);
    return () => clearInterval(timer);
  }, [running, job && job.id]); // eslint-disable-line react-hooks/exhaustive-deps

  async function run() {
    if (!ready || running) return;
    setError(null);
    setStartedAt(Date.now());
    setNow(Date.now());
    try {
      setJob(await startRun({ source, asOf, files }));
    } catch (e) {
      setJob(null);
      setError(e.message);
    }
  }

  const sampleRows = { bonds: overview.dataset === 'sample' ? overview.bonds_in_file : null, trades: null, riskfree_curve: null };

  return (
    <main ref={ref} style={{ position: 'relative', paddingTop: 40, paddingBottom: 120 }}>
      <div style={{ overflow: 'hidden', borderBottom: '6px solid var(--ink)', paddingBottom: 16 }} aria-hidden="true">
        <div data-marquee="1" className="huge" style={{ display: 'flex', width: 'max-content', fontSize: 180, lineHeight: 0.86, fontStretch: '62%', whiteSpace: 'nowrap' }}>
          {[...MARQUEE, ...MARQUEE].map((text, i) => (
            <span key={i} style={{ paddingRight: 48, color: i % 4 === 1 || i % 4 === 3 ? 'transparent' : i % 4 === 2 ? 'var(--blue)' : 'var(--ink)', WebkitTextStroke: i % 2 ? '2px var(--ink)' : '0' }}>{text}</span>
          ))}
        </div>
      </div>

      <div className="grid12 pad" style={{ paddingTop: 40 }}>
        <div style={{ gridColumn: 'span 7', display: 'flex', flexDirection: 'column', gap: 56 }}>
          <section data-reveal="100" style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
            <div style={{ display: 'flex', alignItems: 'baseline', justifyContent: 'space-between' }}>
              <StepTitle n="1" title="CHOOSE DATA" />
              <div role="group" aria-label="Data source" style={{ display: 'flex', border: '1.5px solid var(--ink)' }}>
                {[['sample', 'SAMPLE DATA'], ['upload', 'UPLOAD MY OWN']].map(([value, label]) => (
                  <button key={value} onClick={() => !running && setSource(value)} aria-pressed={source === value}
                    style={{ fontSize: 12, fontWeight: 700, letterSpacing: '.06em', padding: '12px 16px', border: 'none', cursor: 'pointer', background: source === value ? 'var(--ink)' : 'transparent', color: source === value ? 'var(--paper)' : 'var(--ink)', transition: 'all .35s' }}>
                    {label}
                  </button>
                ))}
              </div>
            </div>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, minmax(0,1fr))', gap: 12 }}>
              {SLOTS.map((slot, i) => (
                <FileSlot key={slot.key} index={i} slot={slot} sample={source === 'sample'} file={files[slot.key]} locked={running}
                  rows={sampleRows[slot.key]} onPick={(file) => file && setFiles((f) => ({ ...f, [slot.key]: file }))} />
              ))}
            </div>
            <span className="small">Dates YYYY-MM-DD · rates and coupons as decimals (0.085, not 8.5) · prices per ₹100 face · zero rates continuously compounded</span>
          </section>

          <section data-reveal="200" style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
            <StepTitle n="2" title="VALUE AS OF" note="OPTIONAL" />
            <div style={{ display: 'flex', alignItems: 'flex-end', gap: 24, borderBottom: '1.5px solid var(--ink)', paddingBottom: 8 }}>
              <input type="date" value={asOf} onChange={(e) => setAsOf(e.target.value)} aria-label="Value as of"
                style={{ border: 'none', background: 'transparent', outline: 'none', fontFamily: 'var(--sans)', fontSize: 48, fontWeight: 800, fontStretch: '75%', color: 'inherit', padding: 0 }} />
              <span style={{ flex: 1, fontSize: 13, lineHeight: 1.4, paddingBottom: 8, opacity: 0.7 }}>
                Leave blank to value on the business day after the last date in the data. Only data from before this date is used.
              </span>
            </div>
          </section>

          <section data-reveal="300" style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
            <StepTitle n="3" title="RUN" />
            <button onClick={run} disabled={!ready || running} className="run-btn"
              style={{ cursor: ready && !running ? 'pointer' : 'not-allowed', background: ready && !running ? 'var(--blue)' : 'var(--ink-08)', color: ready && !running ? '#fff' : 'oklch(0.16 0.01 260 / 0.45)' }}>
              <span>{running ? 'RUNNING…' : job && job.phase === 'done' ? 'RUN AGAIN' : 'RUN VALUATION'}</span><span>→</span>
            </button>
            <span className="small">{!ready ? 'ADD ALL THREE FILES TO RUN' : source === 'sample' ? 'ABOUT A MINUTE ON THE SAMPLE DATA' : 'TIME GROWS WITH THE NUMBER OF TRADING DAYS'}</span>
          </section>
        </div>

        <StatusPanel job={job} error={error} elapsed={elapsed} go={go} />
      </div>
    </main>
  );
}
