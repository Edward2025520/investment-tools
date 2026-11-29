const BASE = '/api'

async function request(path, options = {}) {
  const res = await fetch(BASE + path, {
    headers: { 'Content-Type': 'application/json' },
    ...options,
  })
  let body = null
  try {
    body = await res.json()
  } catch (e) {
    body = null
  }
  return { status: res.status, body }
}

export const api = {
  health: () => request('/health'),
  lookup: (q) => request(`/stocks/lookup?q=${encodeURIComponent(q)}`),
  recent: () => request('/stocks/recent'),
  overview: (code) => request(`/stocks/${code}/overview`),
  module: (code, kind, years) =>
    request(`/stocks/${code}/${kind}${years ? `?years=${years}` : ''}`),
  reports: (code) => request(`/stocks/${code}/reports`),
  task: (id) => request(`/tasks/${id}`),
  refresh: (code, kinds) =>
    request(`/stocks/${code}/refresh`, {
      method: 'POST',
      body: JSON.stringify({ kinds }),
    }),
  calcIntrinsic: (code, params) =>
    request(`/stocks/${code}/intrinsic/calc`, {
      method: 'POST',
      body: JSON.stringify(params),
    }),
}

export async function pollTask(id, onStep, timeoutMs = 600000) {
  const started = Date.now()
  while (Date.now() - started < timeoutMs) {
    const { status, body } = await api.task(id)
    if (status === 200 && body) {
      if (onStep) onStep(body)
      if (body.status === 'done' || body.status === 'failed') return body
    }
    await new Promise((r) => setTimeout(r, 2000))
  }
  throw new Error('采集超时')
}
