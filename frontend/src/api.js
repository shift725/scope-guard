class ApiError extends Error {
  constructor(status, data) {
    super(data?.message || '無法處理請求。')
    this.status = status
    this.code = data?.code
    this.fields = data?.fields
  }
}

function csrfToken() {
  return document.cookie
    .split(/;\s*/)
    .find(cookie => cookie.startsWith('csrftoken='))
    ?.slice('csrftoken='.length)
}

async function request(path, { body, signal } = {}) {
  const headers = { Accept: 'application/json' }
  const hasBody = body !== undefined
  if (hasBody) {
    headers['Content-Type'] = 'application/json'
    const token = csrfToken()
    if (token) headers['X-CSRFToken'] = token
  }
  const response = await fetch('/api/v1' + path, {
    method: hasBody ? 'POST' : 'GET',
    credentials: 'same-origin',
    headers,
    body: hasBody ? JSON.stringify(body) : undefined,
    signal,
  })
  const data = await response.json().catch(() => null)
  if (!response.ok) throw new ApiError(response.status, data)
  if (data === null) throw new TypeError('Expected a JSON response')
  return data
}

async function collection(path, signal) {
  const data = await request(path, { signal })
  if (!Array.isArray(data)) throw new TypeError('Expected an array response')
  return data
}

function fieldMessages(value) {
  if (typeof value === 'string') return [value]
  if (value && typeof value === 'object') return Object.values(value).flatMap(fieldMessages)
  return []
}

export function errorMessage(error, fallback) {
  if (!(error instanceof ApiError)) return fallback
  return [...new Set(fieldMessages(error.fields))].join(' ') || error.message
}

export const api = {
  projects: signal => collection('/projects/', signal),
  project: (id, signal) => request(`/projects/${id}/`, { signal }),
  changes: (id, signal) => collection(`/projects/${id}/change-requests/`, signal),
  summary: (id, signal) => request(`/projects/${id}/summary/`, { signal }),
  createProject: body => request('/projects/', { body }),
  createChange: (id, body) => request(`/projects/${id}/change-requests/`, { body }),
  decide: (id, status) => request(`/change-requests/${id}/decision/`, { body: { status } }),
}
