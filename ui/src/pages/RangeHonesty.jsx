// Page 03: is the range honest? Every way we checked it, including where it is not yet.
import { useRef } from 'react';
import { at, dateParts, fixed, pct, thousands } from '../format.js';
import { useIntro } from '../motion.js';

const BUCKET_LABELS = {
  'traded within 7 days': '0–7 DAYS',
  '8-30 days': '8–30 DAYS',
  '31-90 days': '31–90 DAYS',
  'over 90 days': '90+ DAYS',
};

function SectionTitle({ letter, title, headline, note }) {
  return (
    <div className="grid12" style={{ alignItems: 'end' }}>
      <div style={{ gridColumn: 'span 7', display: 'flex', flexDirection: 'column', gap: 14 }}>
        <span className="label" style={{ fontSize: 13 }}>{letter} · {title}</span>
        <span className="huge" style={{ fontSize: 64, lineHeight: 0.85, letterSpacing: '-0.03em', fontStretch: '62%' }}>{headline}</span>
      </div>
      <p style={{ gridColumn: '9 / span 4', margin: 0, fontSize: 15, lineHeight: 1.5 }}>{note}</p>
    </div>
  );
}

/** Shown instead of a chart when a small or short upload has too little history to draw it. */
function NotEnoughData({ what }) {
  return (
    <div style={{ marginTop: 36, padding: 28, border: '1.5px dashed var(--ink-35)', fontSize: 16, lineHeight: 1.4 }}>
      Not enough history yet to show {what}. Ranges start counting once each group has seen enough of its own mistakes.
    </div>
  );
}

function PromisedVsActual({ levels }) {
  const ticks = [40, 50, 60, 70, 80, 90, 100];
  const y = (v) => `${((v - 40) / 60) * 100}%`;
  return (
    <section data-reveal="700" className="rule" style={{ gridColumn: 'span 7' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline' }}>
        <span className="label" style={{ fontSize: 13 }}>A · Promised vs actual, all four levels</span>
        <span className="tiny">BAR TOPS SHOULD MEET THE DIAGONAL</span>
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: '44px minmax(0,1fr)', gap: 10, marginTop: 28 }}>
        <div className="tiny" style={{ position: 'relative', height: 420 }}>
          {ticks.map((v) => <span key={v} style={{ position: 'absolute', right: 0, bottom: y(v), transform: 'translateY(50%)' }}>{v}</span>)}
        </div>
        <div style={{ position: 'relative', height: 420, borderLeft: '1.5px solid var(--ink)', borderBottom: '1.5px solid var(--ink)' }}>
          {ticks.map((v) => <div key={v} style={{ position: 'absolute', left: 0, right: 0, bottom: y(v), height: 1, background: 'var(--ink-08)' }} />)}
          <svg viewBox="0 0 100 100" preserveAspectRatio="none" style={{ position: 'absolute', inset: 0, width: '100%', height: '100%', overflow: 'visible' }} aria-hidden="true">
            <path data-draw="900" d="M0 100 L100 0" stroke="var(--ink)" strokeWidth="1.5" fill="none" vectorEffect="non-scaling-stroke" />
          </svg>
          {levels.map((l, i) => {
            const promised = l.promised * 100;
            const actual = l.actual == null ? 0 : l.actual * 100; // null: no calibrated trade yet
            return (
              <div key={l.level} style={{ position: 'absolute', bottom: 0, left: y(promised), width: 48, marginLeft: -24, height: '100%' }}>
                <div style={{ position: 'absolute', bottom: 0, left: 0, right: 0, height: y(promised), border: '1.5px dashed var(--ink)' }} />
                <div data-grow="y" data-delay={1000 + i * 180} style={{ position: 'absolute', bottom: 0, left: 7, right: 7, height: y(actual), background: 'var(--blue)' }} />
                <div data-reveal={1900 + i * 180} className="huge blue" style={{ position: 'absolute', left: '50%', bottom: y(actual), transform: 'translate(-50%,-14px)', fontSize: 22, fontStretch: '70%', letterSpacing: 0, whiteSpace: 'nowrap' }}>{l.actual == null ? '—' : fixed(actual, 1)}</div>
                <div className="huge" style={{ position: 'absolute', left: '50%', top: '100%', transform: 'translateX(-50%)', paddingTop: 8, fontSize: 18, fontStretch: '62%', letterSpacing: 0 }}>{l.level}%</div>
              </div>
            );
          })}
        </div>
      </div>
      <div style={{ display: 'flex', gap: 24, marginTop: 44, fontSize: 12, fontWeight: 600, letterSpacing: '.04em' }}>
        <span style={{ display: 'flex', alignItems: 'center', gap: 8 }}><span style={{ width: 14, height: 14, border: '1.5px dashed var(--ink)' }} />PROMISED</span>
        <span style={{ display: 'flex', alignItems: 'center', gap: 8 }}><span style={{ width: 14, height: 14, background: 'var(--blue)' }} />SHARE OF NEXT TRADES INSIDE</span>
      </div>
    </section>
  );
}

function MissByRating({ rows: allRows }) {
  const rows = allRows.filter((r) => r.n > 0 && r.model != null && r.last_price != null && r.peer != null);
  const top = rows.length ? Math.max(...rows.map((r) => Math.max(r.model, r.last_price, r.peer))) * 1.05 : 1;
  const scale = (v) => at(v, 0, top);
  const ticks = [0, 0.5, 1, 1.5, 2].filter((t) => t <= top);
  return (
    <section data-reveal="800" className="rule" style={{ gridColumn: 'span 5', display: 'flex', flexDirection: 'column' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline' }}>
        <span className="label" style={{ fontSize: 13 }}>B · Price miss and 90% coverage by rating</span>
        <span className="tiny">₹ PER 100 · LOWER IS BETTER</span>
      </div>
      <div style={{ display: 'flex', gap: 18, marginTop: 22, fontSize: 12, fontWeight: 600, flexWrap: 'wrap' }}>
        <span style={{ display: 'flex', alignItems: 'center', gap: 7 }}><span style={{ width: 14, height: 14, borderRadius: '50%', background: 'var(--blue)' }} />STILLWATER</span>
        <span style={{ display: 'flex', alignItems: 'center', gap: 7 }}><span style={{ width: 12, height: 12, borderRadius: '50%', border: '2.5px solid var(--ink)' }} />LAST PRICE</span>
        <span style={{ display: 'flex', alignItems: 'center', gap: 7 }}><span style={{ width: 11, height: 11, background: 'var(--ink)' }} />PEER AVERAGE</span>
      </div>
      <div style={{ display: 'flex', flexDirection: 'column', marginTop: 18, flex: 1, justifyContent: 'space-between' }}>
        {rows.map((r, i) => {
          const all = r.rating === 'ALL';
          return (
            <div key={r.rating} style={{ display: 'grid', gridTemplateColumns: '64px minmax(0,1fr) 52px 44px', gap: 14, alignItems: 'center', padding: '10px 0', borderTop: all ? '3px solid var(--ink)' : '1px solid var(--ink-14)' }}>
              <span style={{ fontSize: all ? 20 : 15, fontWeight: 800, fontStretch: '125%' }}>{r.rating}</span>
              <div style={{ position: 'relative', height: 24 }} title={`${thousands(r.n)} trades`}>
                <div style={{ position: 'absolute', left: 0, right: 0, top: 11, height: 1, background: 'var(--ink-14)' }} />
                <div data-grow="x" data-delay={1000 + i * 100} style={{ position: 'absolute', top: 10, height: 3, left: scale(r.model), width: at(Math.max(r.peer, r.last_price) - r.model, 0, top), background: 'var(--ink-35)' }} />
                <span style={{ position: 'absolute', top: 6, left: scale(r.peer), width: 11, height: 11, marginLeft: -5.5, background: 'var(--ink)' }} />
                <span style={{ position: 'absolute', top: 5, left: scale(r.last_price), width: 14, height: 14, marginLeft: -7, borderRadius: '50%', border: '2.5px solid var(--ink)', background: 'var(--paper)' }} />
                <span data-pop={1000 + i * 100} style={{ position: 'absolute', top: 3, left: scale(r.model), width: 18, height: 18, marginLeft: -9, borderRadius: '50%', background: 'var(--blue)' }} />
              </div>
              <span className="mono blue" style={{ fontSize: 12, textAlign: 'right', fontWeight: 600 }} title="average price miss">{fixed(r.model)}</span>
              <span className="mono" style={{ fontSize: 12, textAlign: 'right', fontWeight: 600, color: r.coverage_90 != null && r.coverage_90 < 0.87 ? 'var(--blue)' : undefined }} title="share of next trades inside the 90% range">{pct(r.coverage_90, 0)}</span>
            </div>
          );
        })}
        <div className="tiny" style={{ display: 'grid', gridTemplateColumns: '64px minmax(0,1fr) 52px 44px', gap: 14, paddingTop: 6 }}>
          <span />
          <div style={{ position: 'relative', height: 14 }}>
            {ticks.map((t) => <span key={t} style={{ position: 'absolute', left: scale(t), transform: 'translateX(-50%)' }}>{t}</span>)}
          </div>
          <span style={{ textAlign: 'right' }}>MISS ₹</span>
          <span style={{ textAlign: 'right' }}>IN 90%</span>
        </div>
      </div>
    </section>
  );
}

function CoverageOverTime({ rolling, summary, weeks }) {
  if (rolling.length < 2) {
    return (
      <section data-reveal="900" className="rule" style={{ marginTop: 96 }}>
        <span className="label" style={{ fontSize: 13 }}>C · 90% coverage over time</span>
        <NotEnoughData what={`a rolling ${weeks}-week coverage line`} />
      </section>
    );
  }
  const lowY = 84;
  const highY = 96;
  const y = (share) => ((highY - share * 100) / (highY - lowY)) * 300;
  const path = rolling.map((w, i) => `${i ? 'L' : 'M'}${((i / (rolling.length - 1)) * 1000).toFixed(1)} ${y(w.coverage).toFixed(1)}`).join(' ');
  const ticks = [96, 93, 90, 87, 84];
  const months = rolling.filter((_, i) => i % Math.ceil(rolling.length / 6) === 0);
  const offBy = Math.max(Math.abs(summary.min - 0.9), Math.abs(summary.max - 0.9)) * 100;
  const steady = summary.share_within_3pts === 1;
  return (
    <section data-reveal="900" className="rule" style={{ marginTop: 96 }}>
      <SectionTitle
        letter="C" title="90% coverage over time"
        headline={steady ? `NEVER MORE THAN ${fixed(offBy, 1)} POINTS OFF TARGET.` : `INSIDE ±3 POINTS IN ${pct(summary.share_within_3pts, 0)} OF WEEKS.`}
        note={`Rolling ${weeks}-week share of next trades inside the 90% range. If coverage drifts, the ranges widen or narrow on their own to bring it back.`}
      />
      <div style={{ display: 'grid', gridTemplateColumns: '44px minmax(0,1fr)', gap: 10, marginTop: 36 }}>
        <div className="tiny" style={{ position: 'relative', height: 320 }}>
          {ticks.map((v) => <span key={v} style={{ position: 'absolute', right: 0, top: `${((highY - v) / (highY - lowY)) * 100}%`, transform: 'translateY(-50%)' }}>{v}</span>)}
        </div>
        <div style={{ position: 'relative', height: 320, borderLeft: '1.5px solid var(--ink)', borderBottom: '1.5px solid var(--ink)' }}>
          <div style={{ position: 'absolute', left: 0, right: 0, top: '25%', height: '50%', background: 'oklch(0.52 0.19 262 / 0.08)' }} />
          <div style={{ position: 'absolute', left: 0, right: 0, top: '50%', borderTop: '1.5px dashed var(--ink)' }} />
          <span className="tiny" style={{ position: 'absolute', right: 8, top: 'calc(25% + 6px)' }}>TARGET 90 · ±3 BAND</span>
          <svg viewBox="0 0 1000 300" preserveAspectRatio="none" style={{ position: 'absolute', inset: 0, width: '100%', height: '100%', overflow: 'visible' }} aria-label="Rolling coverage line">
            <path data-draw="1100" d={path} fill="none" stroke="var(--blue)" strokeWidth="3" strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
          </svg>
          {rolling.length > 0 && (
            <span data-pop="2600" style={{ position: 'absolute', left: '100%', top: `${(y(rolling[rolling.length - 1].coverage) / 300) * 100}%`, width: 14, height: 14, margin: '-7px 0 0 -7px', borderRadius: '50%', background: 'var(--blue)', boxShadow: '0 0 0 6px oklch(0.52 0.19 262 / 0.2)' }} />
          )}
        </div>
        <div />
        <div className="tiny" style={{ position: 'relative', height: 20 }}>
          {months.map((w) => (
            <span key={w.week} style={{ position: 'absolute', left: `${(rolling.indexOf(w) / (rolling.length - 1)) * 100}%`, top: 6, transform: 'translateX(-50%)' }}>
              {dateParts(w.week).m} {dateParts(w.week).y.slice(2)}
            </span>
          ))}
        </div>
      </div>
    </section>
  );
}

function FreshVsStale({ buckets }) {
  if (!buckets.length) {
    return (
      <section data-reveal="1000" className="rule" style={{ marginTop: 96 }}>
        <span className="label" style={{ fontSize: 13 }}>D · Fresh vs stale bonds</span>
        <NotEnoughData what="coverage by how long ago a bond last traded" />
      </section>
    );
  }
  const worst = Math.min(...buckets.map((b) => b.coverage_90));
  const holds = worst >= 0.87;
  const maxWidth = Math.max(...buckets.map((b) => b.width_bps));
  return (
    <section data-reveal="1000" className="rule" style={{ marginTop: 96 }}>
      <SectionTitle
        letter="D" title="Fresh vs stale bonds"
        headline={holds ? 'OLDER TRADES, WIDER RANGES, SAME 90%.' : `STALE BONDS SLIP TO ${pct(worst, 0)}.`}
        note={holds
          ? "Bonds that haven't traded in a while are harder to price. Their ranges get wider to match, so coverage holds at every age."
          : 'Our own check caught this: ranges barely widen as a trade gets older, so fresh bonds are covered more often than promised and stale ones less. On average it still lands at 90%.'}
      />
      <div style={{ display: 'grid', gridTemplateColumns: `repeat(${buckets.length}, minmax(0,1fr))`, gap: 20, marginTop: 40 }}>
        {buckets.map((b, i) => {
          const short = b.coverage_90 < 0.87;
          return (
            <div key={b.bucket} style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
              <div style={{ position: 'relative', height: 220, background: 'var(--ink-08)', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
                <div style={{ position: 'absolute', left: 0, right: 0, top: '50%', height: 1, background: 'var(--ink-35)' }} />
                <div data-grow="yc" data-delay={1200 + i * 150}
                  style={{ width: '56%', height: `${(b.width_bps / (maxWidth * 1.15)) * 100}%`, background: 'oklch(0.52 0.19 262 / 0.22)', borderTop: '3px solid var(--blue)', borderBottom: '3px solid var(--blue)' }} />
                <span className="tiny" style={{ position: 'absolute', left: 10, top: 10 }}>{fixed(b.width_bps, 0)} BP WIDE</span>
              </div>
              <span style={{ fontSize: 15, fontWeight: 800, letterSpacing: '.04em', fontStretch: '112%' }}>{BUCKET_LABELS[b.bucket] || b.bucket.toUpperCase()}</span>
              <span className={`huge ${short ? 'outline' : ''}`} style={{ fontSize: 72, letterSpacing: '-0.03em', fontStretch: '62%', ...(short ? { WebkitTextStroke: '1.5px var(--blue)' } : {}) }}>
                {fixed(b.coverage_90 * 100, 1)}<span style={{ fontSize: 26 }}>%</span>
              </span>
              <span className="tiny">{thousands(b.n)} TRADES{short ? ' · BELOW TARGET' : ''}</span>
            </div>
          );
        })}
      </div>
    </section>
  );
}

function AgainstTruth({ truth, dataset, goRun }) {
  return (
    <section data-reveal="1100" className="dark" style={{ marginTop: 96, padding: 40, position: 'relative', overflow: 'hidden' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 24 }}>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
          <span className="tiny" style={{ alignSelf: 'flex-start', padding: '4px 8px', background: 'var(--blue-light)', color: 'var(--ink)' }}>E · PRACTICE DATA ONLY</span>
          <span className="huge" style={{ fontSize: 64, lineHeight: 0.85, letterSpacing: '-0.03em', fontStretch: '62%' }}>AGAINST THE HIDDEN TRUTH</span>
        </div>
        <p style={{ margin: 0, maxWidth: 440, fontSize: 15, lineHeight: 1.5, opacity: 0.85 }}>
          The practice market keeps every bond's true price. A trade is the true price plus noise, and our ranges are sized for trades,
          so the calmer true price lands inside them more often than promised. That is the safe side to err on.
        </p>
      </div>
      {truth && dataset === 'sample' ? (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, minmax(0,1fr))', gap: 20, marginTop: 40 }}>
          {truth.map((t, i) => (
            <div key={t.level} style={{ borderTop: '1px solid oklch(1 0 0 / 0.25)', paddingTop: 14, display: 'flex', flexDirection: 'column', gap: 16 }}>
              <span className="huge" style={{ fontSize: 96, lineHeight: 0.8, fontStretch: '62%', color: 'transparent', WebkitTextStroke: '1.5px var(--paper)' }}>{t.level}%</span>
              <div className="mono" style={{ display: 'flex', flexDirection: 'column', gap: 8, fontSize: 11 }}>
                {[['TRADES', t.trades, 'oklch(0.955 0.004 250 / 0.6)'], ['TRUTH', t.truth, 'var(--blue-light)']].map(([name, share, color]) => (
                  <div key={name} style={{ display: 'grid', gridTemplateColumns: '64px minmax(0,1fr) 48px', gap: 10, alignItems: 'center' }}>
                    <span style={{ color: name === 'TRUTH' ? 'var(--blue-light)' : undefined, opacity: name === 'TRUTH' ? 1 : 0.7 }}>{name}</span>
                    <div style={{ height: 8, background: 'oklch(1 0 0 / 0.1)' }}>
                      <div data-grow="x" data-delay={1400 + i * 120} style={{ height: 8, width: `${share * 100}%`, background: color }} />
                    </div>
                    <span style={{ textAlign: 'right', color: name === 'TRUTH' ? 'var(--blue-light)' : undefined }}>{fixed(share * 100, 1)}</span>
                  </div>
                ))}
              </div>
            </div>
          ))}
        </div>
      ) : (
        <div style={{ marginTop: 40, padding: 28, border: '1.5px dashed oklch(1 0 0 / 0.3)', fontSize: 18, lineHeight: 1.4 }}>
          Uploaded data has no hidden truth, so this check only runs on the practice market.{' '}
          <button className="link" style={{ color: 'var(--blue-light)' }} onClick={goRun}>Run the sample again →</button>
        </div>
      )}
    </section>
  );
}

export default function RangeHonesty({ data, goRun }) {
  const ref = useRef(null);
  useIntro(ref, [data]);
  const ninety = data.levels.find((l) => l.level === '90');

  return (
    <main ref={ref} className="pad" style={{ position: 'relative', paddingTop: 40, paddingBottom: 120 }}>
      <div className="grid12" style={{ alignItems: 'end' }}>
        <div style={{ gridColumn: 'span 5', display: 'flex', flexDirection: 'column', gap: 10, overflow: 'hidden' }}>
          <span data-reveal="0" className="small">03/04 · WE PROMISED</span>
          <span data-rise="100" className="huge outline" style={{ fontSize: 250, lineHeight: 0.8, letterSpacing: '-0.05em', fontStretch: '62%', WebkitTextStroke: '2px var(--ink)' }}>90.0</span>
        </div>
        <div style={{ gridColumn: 'span 2', display: 'flex', justifyContent: 'center', paddingBottom: 30 }}>
          <span data-reveal="500" style={{ fontSize: 120, fontWeight: 300, lineHeight: 0.8 }}>≈</span>
        </div>
        <div style={{ gridColumn: 'span 5', display: 'flex', flexDirection: 'column', gap: 10, overflow: 'hidden' }}>
          <span data-reveal="200" className="small">WE DELIVERED · {thousands(data.n)} UNSEEN TRADES</span>
          <span data-rise="300" className="huge blue" style={{ fontSize: 250, lineHeight: 0.8, letterSpacing: '-0.05em', fontStretch: '62%' }}>{ninety.actual == null ? '—' : fixed(ninety.actual * 100, 1)}</span>
        </div>
      </div>
      <p data-reveal="600" style={{ margin: '28px 0 0', maxWidth: 640, fontSize: 18, lineHeight: 1.5 }}>
        A 90% range should catch the next trade 9 times out of 10 — not more, not less. Every guess below was made before the trade
        was seen. Here is every way we checked it, including the one place it falls short.
      </p>

      <div className="grid12" style={{ marginTop: 88 }}>
        <PromisedVsActual levels={data.levels} />
        <MissByRating rows={data.by_rating} />
      </div>
      <CoverageOverTime rolling={data.rolling} summary={data.rolling_summary} weeks={data.rolling_weeks} />
      <FreshVsStale buckets={data.staleness} />
      <AgainstTruth truth={data.truth} dataset={data.dataset} goRun={goRun} />
    </main>
  );
}
