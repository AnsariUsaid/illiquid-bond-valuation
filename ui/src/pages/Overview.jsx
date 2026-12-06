// Page 01: everything priced today, how close the prices land, and whether the ranges keep their word.
import { useEffect, useMemo, useRef, useState } from 'react';
import { RATING_ORDER, STALE_DAYS } from '../constants.js';
import { at, dateParts, fixed, pct, rupee, span, thousands } from '../format.js';
import { prefersReducedMotion, useIntro } from '../motion.js';

const SORTERS = {
  id: (b) => b.id,
  price: (b) => b.price,
  range: (b) => b.high_90 - b.low_90,
  rating: (b) => RATING_ORDER.indexOf(b.rating),
  sector: (b) => b.sector,
  years: (b) => b.years_left,
  days: (b) => (b.days == null ? 1e9 : b.days),
};

function Kpi({ n, title, delay, blue, children }) {
  return (
    <div data-reveal={delay} className={blue ? 'rule-blue' : 'rule'} style={{ gridColumn: 'span 3', display: 'flex', flexDirection: 'column', gap: 20 }}>
      <div className="label" style={{ display: 'flex', gap: 10, alignItems: 'baseline' }}>
        <span className="tiny blue">{n}</span>{title}
      </div>
      {children}
    </div>
  );
}

function MissBar({ name, value, max, delay, blue }) {
  return (
    <div style={{ display: 'grid', gridTemplateColumns: '96px 1fr 44px', gap: 8, alignItems: 'center', fontSize: 12, fontWeight: 600 }}>
      <span>{name}</span>
      <div style={{ height: 12 }}>
        <div data-grow="x" data-delay={delay} style={{ height: 12, width: `${((value ?? 0) / max) * 100}%`, background: blue ? 'var(--blue)' : 'var(--ink)' }} />
      </div>
      <span className="mono" style={{ fontSize: 11, textAlign: 'right' }}>{fixed(value)}</span>
    </div>
  );
}

export default function Overview({ data, openBond, openProof }) {
  const ref = useRef(null);
  useIntro(ref, [data]);

  const [rating, setRating] = useState('All');
  const [sector, setSector] = useState('All');
  const [sort, setSort] = useState({ key: 'id', dir: 1 });

  const date = dateParts(data.value_date);
  const acc = data.accuracy;
  const maxMiss = Math.max(...[acc.model, acc.last_price, acc.peer].filter((x) => x != null), 0.01);
  const matured = data.bonds_in_file - data.bonds_valued;

  const rows = useMemo(() => {
    const key = SORTERS[sort.key];
    return data.bonds
      .filter((b) => (rating === 'All' || b.rating === rating) && (sector === 'All' || b.sector === sector))
      .sort((a, b) => {
        const x = key(a);
        const y = key(b);
        return (typeof x === 'string' ? x.localeCompare(y) : x - y) * sort.dir;
      });
  }, [data.bonds, rating, sector, sort]);

  // Re-animate the rows whenever the filter or sort changes.
  useEffect(() => {
    if (prefersReducedMotion() || !ref.current) return;
    ref.current.querySelectorAll('[data-row]').forEach((el, i) =>
      el.animate([{ opacity: 0, transform: 'translateY(12px)' }, { opacity: 1, transform: 'none' }],
        { duration: 700, delay: Math.min(i, 14) * 35, easing: 'cubic-bezier(.16,1,.3,1)', fill: 'backwards' }));
  }, [rating, sector, sort]);

  const sortBy = (key) => setSort((s) => ({ key, dir: s.key === key ? -s.dir : 1 }));
  const arrow = (key) => (sort.key === key ? (sort.dir > 0 ? '↑' : '↓') : '');

  return (
    <main ref={ref} style={{ position: 'relative' }}>
      <div className="pad" style={{ paddingTop: 36, height: 272, overflow: 'hidden' }}>
        <div data-wdth="1" className="huge" style={{ fontSize: 250, lineHeight: 0.86, letterSpacing: '-0.045em', whiteSpace: 'nowrap' }}>Overview</div>
      </div>
      <div className="grid12 pad" style={{ paddingTop: 16 }}>
        <p data-reveal="300" className="small" style={{ gridColumn: '1 / span 4', margin: 0, fontSize: 12, lineHeight: 1.7 }}>
          01/04 · Every bond priced on {date.dots}, how close those prices land on real trades, and whether the ranges keep their word.
        </p>
      </div>

      <div className="grid12 pad" style={{ paddingTop: 72 }}>
        <Kpi n="01" title="Bonds valued" delay="500">
          <div data-count="600" className="huge" style={{ fontSize: 136, fontStretch: '70%' }}>{data.bonds_valued}</div>
          <span className="small">
            {data.sectors.length} SECTORS · {data.ratings.length} RATINGS{matured > 0 ? ` · ${matured} MATURED EARLIER` : ''}
          </span>
        </Kpi>

        <Kpi n="02" title="Valuation date" delay="600">
          <div style={{ display: 'flex', alignItems: 'flex-end', gap: 12 }}>
            <span className="huge" style={{ fontSize: 136, fontStretch: '70%' }}>{date.d}</span>
            <span style={{ display: 'flex', flexDirection: 'column', fontSize: 30, fontWeight: 800, lineHeight: 0.95, fontStretch: '125%', paddingBottom: 4 }}>
              <span>{date.m}</span><span className="blue">{date.y}</span>
            </span>
          </div>
          <span className="small">{date.dow} · USING {thousands(data.trades_used)} TRADES</span>
        </Kpi>

        <Kpi n="03" title="Average price miss" delay="700">
          <div style={{ display: 'flex', alignItems: 'flex-end', gap: 10 }}>
            <span data-count="800" className="huge blue" style={{ fontSize: 136, fontStretch: '70%' }}>{fixed(acc.model)}</span>
            <span className="small" style={{ paddingBottom: 6 }}>₹ PER 100</span>
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
            <MissBar name="STILLWATER" value={acc.model} max={maxMiss} delay="1100" blue />
            <MissBar name="LAST PRICE" value={acc.last_price} max={maxMiss} delay="1250" />
            <MissBar name="PEER AVERAGE" value={acc.peer} max={maxMiss} delay="1400" />
          </div>
          <span className="tiny">ON THE SAME {thousands(acc.n)} NEXT TRADES</span>
        </Kpi>

        <Kpi n="04" title="90% range honesty" delay="800" blue>
          <div style={{ display: 'flex', alignItems: 'flex-end', justifyContent: 'space-between' }}>
            <span className="huge outline" style={{ fontSize: 96, fontStretch: '70%', letterSpacing: '-0.03em' }}>90.0%</span>
            <span className="tiny" style={{ paddingBottom: 4 }}>PROMISED</span>
          </div>
          <div style={{ display: 'flex', alignItems: 'flex-end', justifyContent: 'space-between' }}>
            <span data-count="1000" className="huge blue" style={{ fontSize: 96, fontStretch: '70%', letterSpacing: '-0.03em' }}>{pct(data.coverage_90.actual)}</span>
            <span className="tiny" style={{ paddingBottom: 4 }}>ACTUAL</span>
          </div>
          <button className="link small" onClick={openProof} style={{ display: 'flex', justifyContent: 'space-between' }}>
            <span>{thousands(data.coverage_90.n)} UNSEEN TRADES CHECKED</span><span>PROOF →</span>
          </button>
        </Kpi>
      </div>

      <div data-reveal="1000" className="grid12 dark" style={{ marginTop: 80, padding: 40 }}>
        {data.problems.count === 0 ? (
          <>
            <div style={{ gridColumn: 'span 5', display: 'flex', alignItems: 'flex-end', gap: 16 }}>
              <span className="huge" style={{ fontSize: 200, lineHeight: 0.78, fontStretch: '62%', color: 'var(--blue-light)' }}>0</span>
              <span style={{ fontSize: 26, fontWeight: 800, lineHeight: 1, fontStretch: '125%', paddingBottom: 6 }}>PROBLEMS<br />FOUND</span>
            </div>
            <p style={{ gridColumn: '7 / span 6', alignSelf: 'end', margin: 0, fontSize: 18, lineHeight: 1.4 }}>
              Every row of bonds.csv, trades.csv and riskfree_curve.csv passed the data check: dates, decimals, ratings, and trades inside each bond's life.
            </p>
          </>
        ) : (
          <>
            <div style={{ gridColumn: 'span 4', display: 'flex', alignItems: 'flex-end', gap: 16 }}>
              <span className="huge" style={{ fontSize: 200, lineHeight: 0.78, fontStretch: '62%', color: 'var(--blue-light)' }}>{data.problems.count}</span>
              <span style={{ fontSize: 26, fontWeight: 800, lineHeight: 1, fontStretch: '125%', paddingBottom: 6 }}>ROWS<br />SKIPPED</span>
            </div>
            <div style={{ gridColumn: '5 / span 8', display: 'grid', gridTemplateColumns: 'repeat(3, minmax(0, 1fr))', gap: 20, alignSelf: 'end' }}>
              {data.problems.rows.slice(0, 3).map((p) => (
                <div key={`${p.file}-${p.line}`} style={{ borderTop: '1px solid oklch(1 0 0 / 0.25)', paddingTop: 12, display: 'flex', flexDirection: 'column', gap: 8 }}>
                  <span className="tiny" style={{ color: 'var(--blue-light)', textTransform: 'uppercase' }}>{p.file} · line {thousands(p.line)}</span>
                  <span style={{ fontSize: 16, lineHeight: 1.35 }}>{p.reason}</span>
                </div>
              ))}
            </div>
          </>
        )}
      </div>

      <div data-reveal="1100" className="pad" style={{ paddingTop: 72, paddingBottom: 120, position: 'relative' }}>
        <div style={{ display: 'flex', alignItems: 'flex-end', justifyContent: 'space-between', gap: 24, marginBottom: 24 }}>
          <div style={{ display: 'flex', alignItems: 'flex-end', gap: 16 }}>
            <span className="huge" style={{ fontSize: 104, lineHeight: 0.8, letterSpacing: '-0.03em', fontStretch: '62%' }}>ALL BONDS</span>
            <span className="small" style={{ paddingBottom: 6 }}>/{rows.length} SHOWN · CLICK A ROW TO EXPLORE</span>
          </div>
          <a className="btn" href="/api/download/valuations.csv" download>DOWNLOAD CSV ↓</a>
        </div>

        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 24, paddingBottom: 16 }}>
          <div style={{ display: 'flex', gap: 4, alignItems: 'center', flexWrap: 'wrap' }}>
            <span className="label" style={{ marginRight: 10 }}>Rating</span>
            {['All', ...data.ratings].map((r) => (
              <button key={r} className={`chip ${rating === r ? 'on' : ''}`} onClick={() => setRating(r)}>{r}</button>
            ))}
          </div>
          <label style={{ display: 'flex', gap: 10, alignItems: 'center' }}>
            <span className="label">Sector</span>
            <select value={sector} onChange={(e) => setSector(e.target.value)}
              style={{ fontSize: 14, fontWeight: 600, background: 'transparent', border: '1.5px solid var(--ink)', padding: '8px 28px 8px 12px', color: 'inherit', borderRadius: 0 }}>
              {['All', ...data.sectors].map((s) => <option key={s} value={s}>{s}</option>)}
            </select>
          </label>
        </div>

        <div className="trow thead">
          <button onClick={() => sortBy('id')}>Bond<span className="blue">{arrow('id')}</span></button>
          <button onClick={() => sortBy('price')} style={{ justifyContent: 'flex-end' }}>Price ₹<span className="blue">{arrow('price')}</span></button>
          <button onClick={() => sortBy('range')}>90% range · ±₹3 window<span className="blue">{arrow('range')}</span></button>
          <button onClick={() => sortBy('rating')}>Rating<span className="blue">{arrow('rating')}</span></button>
          <button onClick={() => sortBy('sector')}>Sector<span className="blue">{arrow('sector')}</span></button>
          <button onClick={() => sortBy('years')} style={{ justifyContent: 'flex-end' }}>Years<span className="blue">{arrow('years')}</span></button>
          <button onClick={() => sortBy('days')} style={{ justifyContent: 'flex-end' }}>Last trade<span className="blue">{arrow('days')}</span></button>
        </div>
        <div style={{ maxHeight: 680, overflow: 'auto' }}>
          {rows.map((b) => {
            const low = b.price - 3;
            const high = b.price + 3;
            const stale = b.days == null || b.days > STALE_DAYS;
            return (
              <div key={b.id} data-row="1" className="trow tbody-row" onClick={() => openBond(b.id)}
                role="button" tabIndex={0} onKeyDown={(e) => e.key === 'Enter' && openBond(b.id)}>
                <div style={{ display: 'flex', flexDirection: 'column', gap: 1, minWidth: 0 }}>
                  <span style={{ fontSize: 17, fontWeight: 700, fontStretch: '112%' }}>{b.id}</span>
                  <span style={{ fontSize: 12, opacity: 0.6 }}>{b.issuer} · {fixed(b.coupon, 2)}%</span>
                </div>
                <span className="mono" style={{ fontSize: 14, textAlign: 'right' }}>{fixed(b.price)}</span>
                <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
                  <div style={{ position: 'relative', height: 14, flex: 1 }}>
                    <div style={{ position: 'absolute', top: 6, left: 0, right: 0, height: 1, background: 'currentColor', opacity: 0.2 }} />
                    <div style={{ position: 'absolute', top: 2, height: 10, left: at(b.low_90, low, high), width: span(b.low_90, b.high_90, low, high), background: 'currentColor', opacity: 0.3 }} />
                    <div style={{ position: 'absolute', top: 0, height: 14, width: 3, left: at(b.price, low, high), marginLeft: -1.5, background: 'currentColor' }} />
                  </div>
                  <span className="tiny" style={{ whiteSpace: 'nowrap' }}>{fixed(b.low_90)} – {fixed(b.high_90)}</span>
                </div>
                <span style={{ fontSize: 16, fontWeight: 800, fontStretch: '125%' }}>{b.rating}</span>
                <span style={{ fontSize: 14 }}>{b.sector}</span>
                <span className="mono" style={{ fontSize: 13, textAlign: 'right' }}>{fixed(b.years_left, 1)}</span>
                <span className="mono" style={{ fontSize: 13, textAlign: 'right', fontWeight: stale ? 800 : 400 }}>
                  {b.days == null ? 'never ●' : `${b.days}d${stale ? ' ●' : ''}`}
                </span>
              </div>
            );
          })}
        </div>
      </div>
    </main>
  );
}
