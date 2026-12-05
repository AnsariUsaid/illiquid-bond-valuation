// Page motion, done with the browser's own Web Animations API.
//
// Elements opt in with data attributes, so page code stays plain layout:
//   data-reveal="300"   fade up from a blur, after 300 ms
//   data-rise="100"     slide up out of a mask (parent needs overflow: hidden)
//   data-grow="x|y|c"   bar grows from the left / bottom / centre (data-delay sets the delay)
//   data-pop="600"      dot pops in
//   data-draw="900"     an SVG line draws itself (clip-path sweep)
//   data-count="800"    the number inside counts up from 0
// Looping, calm background motion:
//   data-wdth           title slowly breathes wider and narrower (Archivo's width axis)
//   data-marquee        text band drifts sideways forever
//   data-spin           slow rotation
//   data-pulse          gentle blink
// Everything shortens (and loops stop) when the user prefers reduced motion.

import { useLayoutEffect } from 'react';

const EASE = 'cubic-bezier(.16,1,.3,1)';

export function prefersReducedMotion() {
  return window.matchMedia('(prefers-reduced-motion: reduce)').matches;
}

function countUp(el, delay, reduced) {
  if (!el.dataset.target) el.dataset.target = el.textContent;
  const text = el.dataset.target;
  const match = text.match(/[\d,]*\.?\d+/);
  if (!match) return;
  const raw = match[0];
  const target = parseFloat(raw.replace(/,/g, ''));
  const decimals = (raw.split('.')[1] || '').length;
  const withCommas = raw.includes(',');
  const before = text.slice(0, match.index);
  const after = text.slice(match.index + raw.length);
  const start = performance.now() + delay;
  const duration = reduced ? 300 : 2000;
  const frame = (now) => {
    let p = Math.min(1, Math.max(0, (now - start) / duration));
    p = 1 - Math.pow(1 - p, 4); // ease out
    const value = (target * p).toFixed(decimals);
    el.textContent = before + (withCommas ? Number(value).toLocaleString('en-IN', { minimumFractionDigits: decimals }) : value) + after;
    if (p < 1) requestAnimationFrame(frame);
  };
  requestAnimationFrame(frame);
}

/** Play every entrance animation inside `root`; returns a function that stops the loops. */
export function playIntro(root) {
  if (!root) return () => {};
  const reduced = prefersReducedMotion();
  const k = reduced ? 0.2 : 1;
  const all = (selector) => root.querySelectorAll(selector);
  const ms = (value, fallback = 0) => (Number(value) || fallback) * k;

  all('[data-reveal]').forEach((el) =>
    el.animate(
      [{ opacity: 0, transform: 'translateY(28px)', filter: 'blur(8px)' }, { opacity: 1, transform: 'none', filter: 'blur(0px)' }],
      { duration: 1400 * k, delay: ms(el.dataset.reveal), easing: EASE, fill: 'both' },
    ));
  all('[data-rise]').forEach((el) =>
    el.animate([{ transform: 'translateY(105%)' }, { transform: 'none' }], { duration: 1500 * k, delay: ms(el.dataset.rise), easing: EASE, fill: 'both' }));
  all('[data-grow]').forEach((el) => {
    const mode = el.dataset.grow;
    el.style.transformOrigin = mode === 'x' ? 'left' : mode === 'y' ? 'bottom' : 'center';
    const from = mode === 'y' || mode === 'yc' ? 'scaleY(0)' : 'scaleX(0)';
    el.animate([{ transform: from }, { transform: 'none' }], { duration: 1500 * k, delay: ms(el.dataset.delay, 300), easing: EASE, fill: 'both' });
  });
  all('[data-pop]').forEach((el) =>
    el.animate([{ transform: 'scale(0)' }, { transform: 'scale(1.35)', offset: 0.6 }, { transform: 'scale(1)' }],
      { duration: 900 * k, delay: ms(el.dataset.pop) + 500 * k, easing: 'ease-out', fill: 'both' }));
  all('[data-draw]').forEach((el) =>
    (el.closest('svg') || el).animate(
      [{ clipPath: 'inset(-20px 100% -20px -20px)' }, { clipPath: 'inset(-20px -20px -20px -20px)' }],
      { duration: 2400 * k, delay: ms(el.dataset.draw), easing: 'cubic-bezier(.65,0,.35,1)', fill: 'both' }));
  all('[data-count]').forEach((el) => countUp(el, ms(el.dataset.count), reduced));

  const loops = [];
  const loop = (el, frames, options) => loops.push(el.animate(frames, { iterations: Infinity, ...options }));
  all('[data-spin]').forEach((el) => loop(el, [{ transform: 'rotate(0)' }, { transform: 'rotate(360deg)' }], { duration: 9000, easing: 'linear' }));
  if (!reduced) {
    all('[data-pulse]').forEach((el) => loop(el, [{ opacity: 1 }, { opacity: 0.2 }], { duration: 1800, direction: 'alternate', easing: 'ease-in-out' }));
    all('[data-wdth]').forEach((el) => loop(el, [{ fontStretch: '72%' }, { fontStretch: '122%' }], { duration: 9000, direction: 'alternate', easing: 'cubic-bezier(.45,0,.55,1)' }));
    all('[data-marquee]').forEach((el) => loop(el, [{ transform: 'translateX(0)' }, { transform: 'translateX(-50%)' }], { duration: 40000, easing: 'linear' }));
  }
  return () => loops.forEach((a) => a.cancel());
}

/** Play a page's entrance animations whenever `deps` change (e.g. new data arrives). */
export function useIntro(ref, deps) {
  useLayoutEffect(() => playIntro(ref.current), deps); // eslint-disable-line react-hooks/exhaustive-deps
}

/** Animate the full-screen page wipe: cover, swap the page, uncover. */
export async function wipe(el, swapPage) {
  if (!el || prefersReducedMotion()) {
    swapPage();
    return;
  }
  const easing = 'cubic-bezier(.76,0,.24,1)';
  el.style.transformOrigin = 'left';
  await el.animate([{ transform: 'scaleX(0)' }, { transform: 'scaleX(1)' }], { duration: 560, easing, fill: 'forwards' }).finished;
  swapPage();
  el.style.transformOrigin = 'right';
  await el.animate([{ transform: 'scaleX(1)' }, { transform: 'scaleX(0)' }], { duration: 640, delay: 260, easing, fill: 'forwards' }).finished;
}
