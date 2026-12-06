// The app shell: header, page wipe, and the data every page shares.
import { useEffect, useRef, useState } from 'react';
import { fetchHonesty, fetchOverview, fetchRun, startRun as postRun } from './api.js';
import { wipe } from './motion.js';
import Header from './components/Header.jsx';
import Overview from './pages/Overview.jsx';
import BondExplorer from './pages/BondExplorer.jsx';
import RangeHonesty from './pages/RangeHonesty.jsx';
import RunPage from './pages/RunPage.jsx';

import { PAGES } from './constants.js';

/** Start the explorer on a bond with a story: traded a few weeks ago, so the blend matters. */
function defaultBond(overview) {
  const candidate = overview.bonds.find((b) => b.days != null && b.days >= 10 && b.days <= 45);
  return (candidate || overview.bonds[0]).id;
}

export default function App() {
  const [page, setPage] = useState(0);
  const [wipeTo, setWipeTo] = useState(0);
  const [overview, setOverview] = useState(null);
  const [honesty, setHonesty] = useState(null);
  const [bondId, setBondId] = useState(null);
  const [error, setError] = useState(null);
  const [version, setVersion] = useState(0); // goes up after each run, so every page reloads its data
  const wipeRef = useRef(null);
  const busy = useRef(false);

  // The current run. Kept here (not on the Run page) so it keeps going while you look at
  // other pages, and every page reloads when it finishes.
  const [job, setJob] = useState(null);
  const [runError, setRunError] = useState(null);
  const [startedAt, setStartedAt] = useState(null);

  async function startRun(params) {
    setRunError(null);
    setStartedAt(Date.now());
    try {
      setJob(await postRun(params));
    } catch (e) {
      setJob(null);
      setRunError(e.message);
    }
  }

  // While a run is going, ask for its progress: one request at a time (each waits for the
  // previous answer), so a slow reply can never arrive after a newer one.
  const runId = job && job.phase === 'running' ? job.id : null;
  useEffect(() => {
    if (!runId) return undefined;
    let stopped = false;
    let timer = null;
    async function poll() {
      try {
        const latest = await fetchRun(runId);
        if (stopped) return;
        setJob(latest);
        setRunError(null); // a later good answer clears an earlier hiccup
        if (latest.phase === 'done') setVersion((v) => v + 1); // runs once: polling stops here
        if (latest.phase !== 'running') return;
      } catch (e) {
        if (stopped) return;
        setRunError(e.message);
      }
      timer = setTimeout(poll, 500);
    }
    timer = setTimeout(poll, 500);
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, [runId]);

  useEffect(() => {
    Promise.all([fetchOverview(), fetchHonesty()])
      .then(([o, h]) => {
        setOverview(o);
        setHonesty(h);
        setBondId((current) => (current && o.bonds.some((b) => b.id === current) ? current : defaultBond(o)));
        setError(null);
      })
      .catch((e) => setError(e.message));
  }, [version]);

  async function go(target, bond) {
    if (bond) setBondId(bond);
    if (busy.current || target === page) {
      window.scrollTo(0, 0);
      return;
    }
    busy.current = true;
    setWipeTo(target);
    await wipe(wipeRef.current, () => {
      setPage(target);
      window.scrollTo(0, 0);
    });
    busy.current = false;
  }

  // No results at all (engine not reachable on first load): nothing to show yet.
  // If a later reload fails, keep the last good results on screen instead (see the banner below),
  // so the header and the Run page stay usable.
  if (error && !overview) {
    return (
      <div className="app pad" style={{ paddingTop: 120 }}>
        <div className="huge" style={{ fontSize: 120, fontStretch: '62%' }}>NO DATA YET</div>
        <p className="small" style={{ maxWidth: 560, marginTop: 24 }}>
          The UI could not reach the engine ({error}). Start everything with <b>make ui</b> and reload.
        </p>
      </div>
    );
  }
  if (!overview || !honesty) {
    return (
      <div className="app" style={{ display: 'grid', placeItems: 'center', minHeight: '100vh' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 14 }}>
          <span className="pulse" style={{ animation: 'none' }} />
          <span className="label">Loading the market…</span>
        </div>
      </div>
    );
  }

  return (
    <div className="app">
      <div className="grid-bg" aria-hidden="true">{Array.from({ length: 12 }, (_, i) => <div key={i} />)}</div>
      <Header page={page} go={go} dataset={overview.dataset} valueDate={overview.value_date} />
      {error && (
        <div className="pad tiny" role="alert" style={{ paddingTop: 12, color: 'var(--blue)' }}>
          COULD NOT LOAD THE NEWEST RESULTS ({error}). SHOWING THE LAST GOOD ONES.
        </div>
      )}
      <div ref={wipeRef} className="wipe" aria-hidden="true">
        <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
          <span className="mono" style={{ fontSize: 14 }}>0{wipeTo + 1} / 04</span>
          <span className="wipe-title">{PAGES[wipeTo]}</span>
        </div>
      </div>
      {page === 0 && <Overview data={overview} openBond={(id) => go(1, id)} openProof={() => go(2)} />}
      {page === 1 && <BondExplorer bonds={overview.bonds} bondId={bondId} pickBond={setBondId} valueDate={overview.value_date} version={version} />}
      {page === 2 && <RangeHonesty data={honesty} goRun={() => go(3)} />}
      {page === 3 && <RunPage overview={overview} go={go} job={job} error={runError} startedAt={startedAt} startRun={startRun} />}
    </div>
  );
}
