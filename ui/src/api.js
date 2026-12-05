// All calls to the Python API live here.

async function getJson(url) {
  const response = await fetch(url);
  if (!response.ok) throw new Error((await response.json().catch(() => ({}))).detail || response.statusText);
  return response.json();
}

export const fetchOverview = () => getJson('/api/overview');
export const fetchHonesty = () => getJson('/api/honesty');
export const fetchBond = (id) => getJson(`/api/bonds/${encodeURIComponent(id)}`);
export const fetchRun = (id) => getJson(`/api/runs/${id}`);

/** Start a run. `files` is { bonds, trades, riskfree_curve } (File objects) when source is 'upload'. */
export async function startRun({ source, asOf, files }) {
  const form = new FormData();
  form.append('source', source);
  form.append('as_of', asOf || '');
  if (source === 'upload') Object.entries(files).forEach(([key, file]) => form.append(key, file));
  const response = await fetch('/api/runs', { method: 'POST', body: form });
  if (!response.ok) throw new Error((await response.json().catch(() => ({}))).detail || response.statusText);
  return response.json();
}
