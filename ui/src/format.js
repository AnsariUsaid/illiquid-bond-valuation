// Small formatting helpers so every page writes numbers the same way.

const MONTHS = ['JAN', 'FEB', 'MAR', 'APR', 'MAY', 'JUN', 'JUL', 'AUG', 'SEP', 'OCT', 'NOV', 'DEC'];
const WEEKDAYS = ['SUNDAY', 'MONDAY', 'TUESDAY', 'WEDNESDAY', 'THURSDAY', 'FRIDAY', 'SATURDAY'];

export const rupee = (x, digits = 2) => (x == null ? '—' : '₹' + x.toFixed(digits));
export const fixed = (x, digits = 2) => (x == null ? '—' : x.toFixed(digits));
export const pct = (share, digits = 1) => (share == null ? '—' : (share * 100).toFixed(digits) + '%');
export const signed = (x, digits = 2) => (x == null ? '—' : (x >= 0 ? '+' : '−') + Math.abs(x).toFixed(digits));
export const thousands = (n) => (n == null ? '—' : n.toLocaleString('en-IN'));

/** '2025-06-30' -> { d: '30', m: 'JUN', y: '2025', dow: 'MONDAY', dots: '30·06·2025', short: '30 JUN 25' } */
export function dateParts(iso) {
  const [y, m, d] = iso.split('-').map(Number);
  const date = new Date(Date.UTC(y, m - 1, d));
  return {
    d: String(d).padStart(2, '0'),
    m: MONTHS[m - 1],
    y: String(y),
    dow: WEEKDAYS[date.getUTCDay()],
    dots: `${String(d).padStart(2, '0')}·${String(m).padStart(2, '0')}·${y}`,
    short: `${String(d).padStart(2, '0')} ${MONTHS[m - 1]} ${String(y).slice(2)}`,
  };
}

/** Position of value x on a 0-100% scale running from `low` to `high`. */
export const at = (x, low, high) => `${(((x - low) / (high - low)) * 100).toFixed(2)}%`;
export const span = (a, b, low, high) => `${((Math.abs(b - a) / (high - low)) * 100).toFixed(2)}%`;
