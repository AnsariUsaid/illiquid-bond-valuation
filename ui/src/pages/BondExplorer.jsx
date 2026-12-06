// Page 02: one bond in depth: its term sheet, today's price and ranges, how that price
// was built, how our past ranges did against its real trades, and its closest neighbours.
import { useEffect, useMemo, useRef, useState } from 'react';
import { fetchBond } from '../api.js';
import { at, dateParts, fixed, signed, span } from '../format.js';
import { useIntro } from '../motion.js';

const HISTORY_SHOWN = 36; // the chart shows the most recent trades so each one stays readable
const BAND_STYLE = { 95: 0.14, 90: 0.28, 80: 0.5, 50: 1 }; // opacity of each range level

function SearchBar({ bonds, pickBond }) {
  const [query, setQuery] = useState('');
  const [open, setOpen] = useState(false);
  const q = query.trim().toLowerCase();
  const matches = (q
    ? bonds.filter((b) => `${b.id} ${b.issuer} ${b.sector} ${b.rating}`.toLowerCase().includes(q))
    : bonds).slice(0, 8);

  const choose = (id) => {
    pickBond(id);
    setQuery('');
    setOpen(false);
  };

  return (
    <div data-reveal="0" style={{ position: 'relative', zIndex: 5 }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 20, borderBottom: '6px solid var(--ink)', paddingBottom: 10 }}>
        <span className="small" style={{ whiteSpace: 'nowrap' }}>02/04 · FIND</span>
        <input
          value={query}
          aria-label="Search bonds"
          placeholder="Search by bond, issuer, sector or rating"
          onChange={(e) => { setQuery(e.target.value); setOpen(true); }}
          onFocus={() => setOpen(true)}
          onBlur={() => setTimeout(() => setOpen(false), 120)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && matches[0]) { choose(matches[0].id); e.target.blur(); }
            if (e.key === 'Escape') e.target.blur();
          }}
          style={{ flex: 1, minWidth: 0, border: 'none', background: 'transparent', outline: 'none', fontFamily: 'var(--sans)', fontSize: 44, fontWeight: 700, letterSpacing: '-0.02em', fontStretch: '75%', color: 'inherit', padding: 0 }}
        />
        <span className="small" style={{ whiteSpace: 'nowrap' }}>{bonds.length} BONDS</span>
      </div>
      {open && (
        <div className="dark" style={{ position: 'absolute', left: 0, right: 0, top: '100%', maxHeight: 420, overflow: 'auto', boxShadow: '0 30px 60px -20px rgba(0,0,0,.4)' }}>
          {matches.map((m) => (
            <button key={m.id} onMouseDown={(e) => { e.preventDefault(); choose(m.id); }} className="match-row"
              style={{ all: 'unset', boxSizing: 'border-box', width: '100%', cursor: 'pointer', display: 'grid', gridTemplateColumns: '160px minmax(0,1fr) 160px 60px', gap: 20, alignItems: 'baseline', padding: '14px 20px', borderBottom: '1px solid oklch(1 0 0 / 0.1)' }}>
              <span style={{ fontSize: 20, fontWeight: 700, fontStretch: '112%' }}>{m.id}</span>
              <span style={{ fontSize: 14, opacity: 0.7 }}>{m.issuer} · {fixed(m.coupon, 2)}% · {fixed(m.years_left, 1)}y</span>
              <span className="small" style={{ opacity: 0.7 }}>{m.sector}</span>
              <span style={{ fontWeight: 800, fontStretch: '125%', textAlign: 'right' }}>{m.rating}</span>
            </button>
          ))}
          {matches.length === 0 && <div className="small" style={{ padding: '18px 20px', opacity: 0.7 }}>NO BONDS MATCH “{query}”</div>}
        </div>
      )}
    </div>
  );
}

function TermSheet({ d }) {
  const t = d.terms;
  const rows = [
    ['ISSUER', d.issuer, 17, '100%'],
    ['RATING', t.rating, 30, '125%'],
    ['SECTOR', t.sector, 17, '100%'],
    ['COUPON', `${fixed(t.coupon, 2)}% · ${t.frequency.toLowerCase()}`, 20, '80%'],
    ['MATURITY', `${dateParts(t.maturity_date).short} · ${fixed(t.years_left, 1)}y left`, 18, '80%'],
    ['ISSUED', dateParts(t.issue_date).short, 17, '100%'],
    ['SENIORITY', t.seniority, 17, '100%'],
    ['DAY COUNT', t.day_count, 17, '100%'],
    ['ISSUE SIZE', `${fixed(t.issue_size, 0)} cr`, 17, '100%'],
  ];
  return (
    <div data-reveal="200" className="dark" style={{ gridColumn: 'span 4', display: 'flex', flexDirection: 'column' }}>
      <div style={{ padding: '22px 24px 18px', display: 'flex', justifyContent: 'space-between', alignItems: 'baseline' }}>
        <span className="label" style={{ letterSpacing: '.1em' }}>Term sheet</span>
        <span className="tiny" style={{ opacity: 0.6 }}>{d.id}</span>
      </div>
      {/* ticket notches */}
      <div style={{ position: 'relative', height: 0, borderTop: '1.5px dashed oklch(1 0 0 / 0.3)', margin: '0 24px' }}>
        <span style={{ position: 'absolute', left: -36, top: -12, width: 24, height: 24, borderRadius: '50%', background: 'var(--paper)' }} />
        <span style={{ position: 'absolute', right: -36, top: -12, width: 24, height: 24, borderRadius: '50%', background: 'var(--paper)' }} />
      </div>
      <div style={{ padding: '10px 24px 24px', display: 'flex', flexDirection: 'column', flex: 1 }}>
        {rows.map(([k, v, size, stretch]) => (
          <div key={k} style={{ display: 'flex', alignItems: 'baseline', gap: 10, padding: '11px 0', borderBottom: '1px solid oklch(1 0 0 / 0.12)' }}>
            <span className="tiny" style={{ opacity: 0.6, whiteSpace: 'nowrap' }}>{k}</span>
            <span style={{ flex: 1 }} />
            <span style={{ fontSize: size, fontWeight: 700, fontStretch: stretch, textAlign: 'right' }}>{v}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

function TodaysPrice({ d }) {
  const lv = Object.fromEntries(d.levels.map((l) => [l.level, l]));
  const pad = (lv[95].high - lv[95].low) * 0.15;
  const low = lv[95].low - pad;
  const high = lv[95].high + pad;
  const order = ['95', '90', '80', '50'];
  const ticks = [lv[95].low, lv[90].low, d.price, lv[90].high, lv[95].high];
  return (
    <div data-reveal="300" className="rule-blue" style={{ gridColumn: 'span 8', display: 'flex', flexDirection: 'column', gap: 22 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline' }}>
        <span className="label">Today's price · {dateParts(d.value_date).dots}</span>
        <span className="tiny">₹ PER 100 FACE · CLEAN</span>
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0,1fr) 260px', gap: 32, alignItems: 'end' }}>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
          <span data-count="400" className="huge blue" style={{ fontSize: 168, lineHeight: 0.8, letterSpacing: '-0.045em', fontStretch: '68%' }}>{fixed(d.price)}</span>
          <div style={{ position: 'relative', height: 150, marginTop: 10 }}>
            {order.map((level, i) => (
              <div key={level} data-grow="c" data-delay={300 + i * 140}
                style={{ position: 'absolute', left: at(lv[level].low, low, high), width: span(lv[level].low, lv[level].high, low, high), top: `${i * 13}%`, height: `${100 - i * 26}%`, background: `oklch(0.52 0.19 262 / ${BAND_STYLE[level]})` }} />
            ))}
            <div style={{ position: 'absolute', left: at(d.price, low, high), top: -10, bottom: -10, width: 3, marginLeft: -1.5, background: 'var(--ink)' }} />
          </div>
          <div style={{ position: 'relative', height: 28, borderTop: '1.5px solid var(--ink)' }}>
            {ticks.map((v, i) => (
              <span key={i}>
                <span className="tiny" style={{ position: 'absolute', left: at(v, low, high), top: 6, transform: 'translateX(-50%)', whiteSpace: 'nowrap' }}>{fixed(v)}</span>
                <span style={{ position: 'absolute', left: at(v, low, high), top: -6, width: 1.5, height: 6, background: 'var(--ink)' }} />
              </span>
            ))}
          </div>
        </div>
        <div className="thin-rule" style={{ display: 'flex', flexDirection: 'column' }}>
          {order.map((level) => (
            <div key={level} style={{ display: 'grid', gridTemplateColumns: '78px minmax(0,1fr)', alignItems: 'center', gap: 12, padding: '10px 0', borderBottom: '1px solid var(--ink-14)' }}>
              <span className="huge" style={{ fontSize: 40, lineHeight: 0.9, fontStretch: '62%', display: 'flex', alignItems: 'center', gap: 8, letterSpacing: '-0.02em' }}>
                <span style={{ width: 10, height: 28, background: `oklch(0.52 0.19 262 / ${BAND_STYLE[level]})` }} />{level}%
              </span>
              <div className="mono" style={{ display: 'flex', flexDirection: 'column', gap: 2, fontSize: 12 }}>
                <span>{fixed(lv[level].low)} – {fixed(lv[level].high)}</span>
                <span style={{ fontSize: 10, opacity: 0.55 }}>±{fixed((lv[level].high - lv[level].low) / 2)} ₹</span>
              </div>
            </div>
          ))}
          {!d.calibrated && <span className="tiny" style={{ paddingTop: 8 }}>NOT YET CALIBRATED · TOO LITTLE HISTORY</span>}
        </div>
      </div>
    </div>
  );
}

function PriceBuild({ d }) {
  const b = d.build;
  const companyRupees = b.with_company_price - b.model_price;
  // One row per step (a small waterfall), so labels never collide even when values are close.
  const steps = [
    ['A · MODEL', b.model_price, 'var(--paper)', '50%'],
    ['A + B · WITH COMPANY', b.with_company_price, 'var(--ink)', '50%'],
    ...(b.has_trade ? [['C · LAST TRADE, MOVED TO TODAY', b.last_trade_view_price, 'var(--paper)', '0']] : []),
    ['TODAY\'S PRICE', b.final_price, 'var(--blue)', '0'],
  ];
  const values = steps.map((step) => step[1]);
  const pad = Math.max((Math.max(...values) - Math.min(...values)) * 0.25, 0.05);
  const low = Math.min(...values) - pad;
  const high = Math.max(...values) + pad;

  return (
    <section data-reveal="400" style={{ marginTop: 96 }}>
      <div style={{ display: 'flex', alignItems: 'flex-end', justifyContent: 'space-between', gap: 24, borderBottom: '6px solid var(--ink)', paddingBottom: 14 }}>
        <span className="huge" style={{ fontSize: 72, lineHeight: 0.85, letterSpacing: '-0.03em', fontStretch: '62%' }}>HOW THIS PRICE WAS BUILT</span>
        <span className="small" style={{ textAlign: 'right' }}>THREE STEPS · READ LEFT TO RIGHT</span>
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0,1fr) 70px minmax(0,1fr) 70px minmax(0,1.15fr) 70px minmax(0,1fr)', alignItems: 'stretch', marginTop: 28 }}>
        <div className="thin-rule" style={{ display: 'flex', flexDirection: 'column', gap: 14, paddingTop: 12 }}>
          <span className="tiny">A · SIMILAR-BONDS MODEL</span>
          <span className="huge" style={{ fontSize: 76, lineHeight: 0.85, letterSpacing: '-0.03em', fontStretch: '70%' }}>{fixed(b.model_price)}</span>
          <span style={{ fontSize: 14, lineHeight: 1.45 }}>
            What a {d.terms.rating} {d.terms.sector} bond with this coupon and maturity is worth: a spread of {fixed(b.model_bps, 0)} bp over government bonds.
          </span>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 64, fontWeight: 300 }}>+</div>
        <div className="thin-rule" style={{ display: 'flex', flexDirection: 'column', gap: 14, paddingTop: 12 }}>
          <span className="tiny">B · COMPANY CORRECTION</span>
          <span className="huge" style={{ fontSize: 76, lineHeight: 0.85, letterSpacing: '-0.03em', fontStretch: '70%' }}>{signed(companyRupees)}</span>
          <span style={{ fontSize: 14, lineHeight: 1.45 }}>
            {d.issuer}'s bonds trade {b.company_bps > 0 ? 'cheaper' : 'richer'} than similar bonds ({signed(b.company_bps, 0)} bp), trusted more the more often it trades. Subtotal {fixed(b.with_company_price)}.
          </span>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 44, fontWeight: 300 }}>⇄</div>
        <div className="thin-rule" style={{ display: 'flex', flexDirection: 'column', gap: 14, paddingTop: 12 }}>
          <span className="tiny">C · BLEND WITH ITS LAST TRADE</span>
          {b.has_trade ? (
            <>
              <div style={{ display: 'flex', alignItems: 'flex-end', gap: 14 }}>
                <span className="huge" style={{ fontSize: 76, lineHeight: 0.85, letterSpacing: '-0.03em', fontStretch: '70%' }}>{fixed(b.last_trade_price)}</span>
                <span className="small" style={{ lineHeight: 1.5, paddingBottom: 2 }}>TRADED<br />{b.days_since_trade} DAYS AGO</span>
              </div>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                <div className="label" style={{ display: 'flex', justifyContent: 'space-between', letterSpacing: '.06em' }}>
                  <span>Trust in last trade</span><span className="blue">{Math.round(b.trust * 100)}%</span>
                </div>
                <div style={{ height: 12, background: 'var(--ink-08)' }}>
                  <div data-grow="x" data-delay="700" style={{ height: 12, width: `${b.trust * 100}%`, background: 'var(--blue)' }} />
                </div>
                <span style={{ fontSize: 13, lineHeight: 1.4, opacity: 0.7 }}>
                  Moved to today's market, that trade says {fixed(b.last_trade_view_price)}. How much to trust it is learned from past guesses for bonds that last traded about as long ago.
                </span>
              </div>
            </>
          ) : (
            <>
              <span className="huge outline" style={{ fontSize: 76, lineHeight: 0.85, fontStretch: '70%' }}>NONE</span>
              <span style={{ fontSize: 14, lineHeight: 1.45 }}>This bond has never traded, so the price rests on A and B alone, and its ranges are wider.</span>
            </>
          )}
        </div>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 64, fontWeight: 300 }}>=</div>
        <div style={{ display: 'flex', flexDirection: 'column', justifyContent: 'space-between', gap: 14, padding: '12px 18px 18px', background: 'var(--blue)', color: '#fff' }}>
          <span className="tiny">TODAY'S PRICE</span>
          <span className="huge" style={{ fontSize: 76, lineHeight: 0.85, letterSpacing: '-0.03em', fontStretch: '70%' }}>{fixed(b.final_price)}</span>
          <span className="tiny" style={{ lineHeight: 1.7 }}>
            SPREAD {fixed(b.model_bps, 0)} {signed(b.company_bps, 0)}{b.has_trade ? ` + ${fixed(b.trust)} × ${signed(b.own_gap_bps, 0)}` : ''} = {fixed(b.final_bps, 0)} BP
          </span>
        </div>
      </div>

      <div style={{ marginTop: 48, display: 'flex', flexDirection: 'column' }} aria-label="The same steps on one price scale">
        {steps.map(([label, value, color, radius], i) => (
          <div key={label} style={{ display: 'grid', gridTemplateColumns: '240px minmax(0,1fr) 80px', gap: 16, alignItems: 'center', height: 34, borderBottom: '1px solid var(--ink-14)' }}>
            <span className="tiny">{label}</span>
            <div style={{ position: 'relative', height: 34 }}>
              <div style={{ position: 'absolute', left: 0, right: 0, top: 16, height: 1.5, background: 'var(--ink-14)' }} />
              {i > 0 && (
                <div data-grow="x" data-delay={800 + i * 200}
                  style={{ position: 'absolute', top: 15, height: 4, left: at(Math.min(values[i - 1], value), low, high), width: span(values[i - 1], value, low, high), background: i === steps.length - 1 ? 'var(--blue)' : 'var(--ink)' }} />
              )}
              <span data-pop={700 + i * 200}
                style={{ position: 'absolute', top: 9, left: at(value, low, high), width: 16, height: 16, marginLeft: -8, borderRadius: radius, background: color, border: '2px solid var(--ink)' }} />
            </div>
            <span className="mono" style={{ fontSize: 12, fontWeight: 600, textAlign: 'right' }}>{fixed(value, 3)}</span>
          </div>
        ))}
        <div className="tiny" style={{ display: 'grid', gridTemplateColumns: '240px minmax(0,1fr) 80px', gap: 16, paddingTop: 6 }}>
          <span /><span style={{ display: 'flex', justifyContent: 'space-between' }}><span>{fixed(low)}</span><span>₹ PER 100</span><span>{fixed(high)}</span></span><span />
        </div>
      </div>
    </section>
  );
}

function PastTrades({ d }) {
  const all = d.history.filter((h) => h.calibrated);
  const shown = all.slice(-HISTORY_SHOWN);
  const [hover, setHover] = useState(null);
  if (shown.length < 2) {
    return (
      <section data-reveal="500" style={{ marginTop: 96 }}>
        <div className="huge" style={{ fontSize: 72, lineHeight: 0.85, fontStretch: '62%', borderBottom: '6px solid var(--ink)', paddingBottom: 14 }}>EVERY PAST TRADE</div>
        <p style={{ fontSize: 16, marginTop: 20 }}>Too few trades of this bond to draw its history. Pick a more active bond to see the ranges at work.</p>
      </section>
    );
  }
  const inside = all.filter((h) => h.inside).length;
  const ys = shown.flatMap((h) => [h.low, h.high, h.actual]);
  const y0 = Math.min(...ys) - 0.3;
  const y1 = Math.max(...ys) + 0.3;
  const yp = (v) => ((y1 - v) / (y1 - y0)) * 100;
  const step = [0.25, 0.5, 1, 2, 5].find((s) => (y1 - y0) / s <= 6);
  const yTicks = [];
  for (let v = Math.ceil(y0 / step) * step; v <= y1; v += step) yTicks.push(v);
  const x = (i) => 3 + (i / (shown.length - 1)) * 94;
  const current = shown[hover ?? shown.length - 1];

  return (
    <section data-reveal="500" style={{ marginTop: 96 }}>
      <div className="grid12" style={{ alignItems: 'end', borderBottom: '6px solid var(--ink)', paddingBottom: 14 }}>
        <span className="huge" style={{ gridColumn: 'span 7', fontSize: 72, lineHeight: 0.85, letterSpacing: '-0.03em', fontStretch: '62%' }}>EVERY PAST TRADE</span>
        <span style={{ gridColumn: 'span 5', fontSize: 15, lineHeight: 1.45 }}>
          Each bar is our 90% range, made before we saw the trade. Each dot is where the bond really traded.{' '}
          <b className="blue">{inside} of {all.length}</b> landed inside{all.length > shown.length ? ` (last ${shown.length} drawn)` : ''}.
        </span>
      </div>
      <div className="mono" style={{ display: 'grid', gridTemplateColumns: 'repeat(5, auto) 1fr', gap: 28, alignItems: 'baseline', padding: '16px 0', fontSize: 12, whiteSpace: 'nowrap', borderBottom: '1px solid var(--ink-14)' }}>
        <span style={{ fontWeight: 700 }}>{dateParts(current.date).short}</span>
        <span>GUESS {fixed(current.guess)}</span>
        <span>RANGE {fixed(current.low)}–{fixed(current.high)}</span>
        <span>TRADED {fixed(current.actual)}</span>
        <span style={{ padding: '2px 8px', background: current.inside ? 'var(--ink)' : 'var(--blue)', color: '#fff' }}>{current.inside ? 'INSIDE' : 'OUTSIDE'}</span>
        <span style={{ textAlign: 'right', opacity: 0.55 }}>HOVER THE CHART</span>
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: '64px minmax(0,1fr)', gap: 12, marginTop: 20 }}>
        <div className="tiny" style={{ position: 'relative', height: 380 }}>
          {yTicks.map((v) => <span key={v} style={{ position: 'absolute', right: 0, top: `${yp(v)}%`, transform: 'translateY(-50%)' }}>{fixed(v)}</span>)}
        </div>
        <div style={{ position: 'relative', height: 380, borderLeft: '1.5px solid var(--ink)', borderBottom: '1.5px solid var(--ink)' }} onMouseLeave={() => setHover(null)}>
          {yTicks.map((v) => <div key={v} style={{ position: 'absolute', left: 0, right: 0, top: `${yp(v)}%`, height: 1, background: 'var(--ink-08)' }} />)}
          <svg viewBox="0 0 100 100" preserveAspectRatio="none" style={{ position: 'absolute', inset: 0, width: '100%', height: '100%', overflow: 'visible' }} aria-hidden="true">
            <polyline data-draw="900" points={shown.map((h, i) => `${x(i).toFixed(2)},${yp(h.guess).toFixed(2)}`).join(' ')}
              fill="none" stroke="oklch(0.52 0.19 262 / 0.55)" strokeWidth="1.5" vectorEffect="non-scaling-stroke" />
          </svg>
          {shown.map((h, i) => (
            <div key={i} onMouseEnter={() => setHover(i)}
              style={{ position: 'absolute', top: 0, bottom: 0, left: `${x(i)}%`, width: `${94 / (shown.length - 1)}%`, transform: 'translateX(-50%)', background: i === (hover ?? shown.length - 1) ? 'oklch(0.52 0.19 262 / 0.08)' : 'transparent', transition: 'background .3s', cursor: 'crosshair' }}>
              <div data-grow="yc" data-delay={600 + i * 35}
                style={{ position: 'absolute', left: '50%', width: 14, marginLeft: -7, top: `${yp(h.high)}%`, height: `${yp(h.low) - yp(h.high)}%`, background: 'oklch(0.52 0.19 262 / 0.22)', borderTop: '2px solid var(--blue)', borderBottom: '2px solid var(--blue)' }} />
              <div style={{ position: 'absolute', left: '50%', width: 22, marginLeft: -11, height: 2, top: `${yp(h.guess)}%`, background: 'var(--blue)' }} />
              <div data-pop={600 + i * 35}
                style={{ position: 'absolute', left: '50%', width: 14, height: 14, margin: '-7px 0 0 -7px', borderRadius: '50%', top: `${yp(h.actual)}%`, background: h.inside ? 'var(--ink)' : 'var(--paper)', border: `3px solid ${h.inside ? 'var(--ink)' : 'var(--blue)'}` }} />
            </div>
          ))}
        </div>
        <div />
        <div className="tiny" style={{ display: 'flex', justifyContent: 'space-between' }}>
          <span>{dateParts(shown[0].date).short}</span><span>{dateParts(shown[shown.length - 1].date).short}</span>
        </div>
      </div>
      <div style={{ display: 'flex', gap: 28, marginTop: 20, fontSize: 12, fontWeight: 600, letterSpacing: '.04em' }}>
        <span style={{ display: 'flex', alignItems: 'center', gap: 8 }}><span style={{ width: 14, height: 18, background: 'oklch(0.52 0.19 262 / 0.22)', borderTop: '2px solid var(--blue)', borderBottom: '2px solid var(--blue)' }} />90% RANGE BEFORE THE TRADE</span>
        <span style={{ display: 'flex', alignItems: 'center', gap: 8 }}><span style={{ width: 18, height: 2, background: 'var(--blue)' }} />OUR GUESS</span>
        <span style={{ display: 'flex', alignItems: 'center', gap: 8 }}><span style={{ width: 12, height: 12, borderRadius: '50%', background: 'var(--ink)' }} />TRADE INSIDE</span>
        <span style={{ display: 'flex', alignItems: 'center', gap: 8 }}><span style={{ width: 12, height: 12, borderRadius: '50%', background: 'var(--paper)', border: '3px solid var(--blue)' }} />TRADE OUTSIDE</span>
      </div>
    </section>
  );
}

function Neighbours({ d, pickBond }) {
  if (!d.similar.length) return null;
  return (
    <section data-reveal="600" style={{ marginTop: 96 }}>
      <div style={{ display: 'flex', alignItems: 'flex-end', justifyContent: 'space-between', borderBottom: '6px solid var(--ink)', paddingBottom: 14 }}>
        <span className="huge" style={{ fontSize: 72, lineHeight: 0.85, letterSpacing: '-0.03em', fontStretch: '62%' }}>NEIGHBOURS</span>
        <span className="small" style={{ textAlign: 'right' }}>SAME RATING · CLOSEST SPREAD · CLICK TO OPEN</span>
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(5, minmax(0,1fr))', gap: 12, marginTop: 24 }}>
        {d.similar.map((s, i) => {
          const low = s.price - 3;
          const high = s.price + 3;
          return (
            <button key={s.id} data-reveal={700 + i * 80} onClick={() => pickBond(s.id)} className="neighbour"
              style={{ all: 'unset', boxSizing: 'border-box', cursor: 'pointer', display: 'flex', flexDirection: 'column', gap: 18, padding: 18, border: '1.5px solid var(--ink)', minHeight: 190 }}>
              <div className="tiny" style={{ display: 'flex', justifyContent: 'space-between' }}><span>{s.sector.toUpperCase()}</span><span>{fixed(s.spread_bps, 0)} BP</span></div>
              <span style={{ fontSize: 28, fontWeight: 800, fontStretch: '80%', lineHeight: 0.95 }}>{s.id}</span>
              <div style={{ position: 'relative', height: 14 }}>
                <div style={{ position: 'absolute', top: 6, left: 0, right: 0, height: 1, background: 'currentColor', opacity: 0.25 }} />
                <div style={{ position: 'absolute', top: 2, height: 10, left: at(s.low_90, low, high), width: span(s.low_90, s.high_90, low, high), background: 'var(--blue)', opacity: 0.35 }} />
                <div style={{ position: 'absolute', top: 0, height: 14, width: 3, left: at(s.price, low, high), marginLeft: -1.5, background: 'currentColor' }} />
              </div>
              <span className="mono" style={{ fontSize: 13 }}>₹{fixed(s.price)} <span style={{ opacity: 0.55 }}>· {s.issuer}</span></span>
            </button>
          );
        })}
      </div>
    </section>
  );
}

export default function BondExplorer({ bonds, bondId, pickBond, version }) {
  const [detail, setDetail] = useState(null);
  const [error, setError] = useState(null);
  const ref = useRef(null);

  useEffect(() => {
    // If you click a second bond before the first one loads, the first answer must not win.
    let live = true;
    setError(null);
    fetchBond(bondId)
      .then((d) => live && setDetail(d))
      .catch((e) => live && setError(e.message));
    return () => {
      live = false;
    };
  }, [bondId, version]);
  useIntro(ref, [detail]);

  const row = useMemo(() => bonds.find((b) => b.id === bondId), [bonds, bondId]);

  return (
    <main ref={ref} className="pad" style={{ position: 'relative', paddingTop: 40, paddingBottom: 120 }}>
      <SearchBar bonds={bonds} pickBond={pickBond} />
      {error && <p className="small" style={{ marginTop: 40 }}>Could not load {bondId}: {error}</p>}
      {detail && detail.id === bondId && (
        <>
          <div className="grid12" style={{ marginTop: 48, alignItems: 'end' }}>
            <div style={{ gridColumn: 'span 8', overflow: 'hidden' }}>
              <div data-rise="0" className="huge" style={{ fontSize: 150, lineHeight: 0.84, fontStretch: '80%', whiteSpace: 'nowrap' }}>{detail.id}</div>
            </div>
            <div data-reveal="100" style={{ gridColumn: 'span 4', display: 'flex', flexDirection: 'column', gap: 6, paddingBottom: 10 }}>
              <span style={{ fontSize: 26, fontWeight: 700, fontStretch: '112%' }}>{detail.issuer} · {detail.terms.rating}</span>
              <span className="small">
                {detail.terms.sector.toUpperCase()} · {fixed(detail.terms.coupon, 2)}% COUPON · SPREAD {fixed(detail.spread_bps, 0)} BP
                {row && row.days != null ? ` · LAST TRADED ${row.days}D AGO` : ' · NEVER TRADED'}
              </span>
            </div>
          </div>
          <div className="grid12" style={{ marginTop: 40 }}>
            <TermSheet d={detail} />
            <TodaysPrice d={detail} />
          </div>
          <PriceBuild d={detail} />
          <PastTrades d={detail} />
          <Neighbours d={detail} pickBond={(id) => { pickBond(id); window.scrollTo({ top: 0, behavior: 'smooth' }); }} />
        </>
      )}
    </main>
  );
}
