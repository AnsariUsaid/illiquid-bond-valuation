import { useEffect, useRef } from 'react';
import { PAGES } from '../constants.js';
import { dateParts } from '../format.js';
import { playIntro } from '../motion.js';

export default function Header({ page, go, dataset, valueDate }) {
  const ref = useRef(null);
  useEffect(() => playIntro(ref.current), []); // starts the pulse loop

  return (
    <header ref={ref} className="header">
      <button className="brand" onClick={() => go(0)}>STILLWATER</button>
      <nav className="nav" aria-label="Pages">
        {PAGES.map((label, i) => (
          <button key={label} className={page === i ? 'on' : ''} onClick={() => go(i)} aria-current={page === i ? 'page' : undefined}>
            <span className="mono" style={{ fontSize: 9 }}>0{i + 1}</span>{label}
          </button>
        ))}
      </nav>
      <span className="status">
        <span className="pill">{dataset === 'sample' ? 'SAMPLE DATA' : 'YOUR DATA'}</span>
        <span style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <span className="pulse" data-pulse="1" />AS OF {dateParts(valueDate).dots}
        </span>
      </span>
    </header>
  );
}
