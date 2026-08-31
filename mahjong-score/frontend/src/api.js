function detailMessage(data) {
  if (!data) return '请求失败'
  if (typeof data.detail === 'string') return data.detail
  if (Array.isArray(data.detail)) {
    return data.detail.map((item) => item.msg || JSON.stringify(item)).join('；')
  }
  return '请求失败'
}

export async function api(path, { method = 'GET', body, token } = {}) {
  const headers = { 'Content-Type': 'application/json' }
  if (token) headers.Authorization = `Bearer ${token}`
  const res = await fetch(path, {
    method,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  const data = await res.json().catch(() => ({}))
  if (!res.ok) {
    throw new Error(detailMessage(data))
  }
  return data
}

export function createRoom(nickname) {
  return api('/api/rooms', { method: 'POST', body: { nickname } })
}

export function joinRoom(code, nickname) {
  return api(`/api/rooms/${code}/join`, { method: 'POST', body: { nickname } })
}

export function fetchRoom(code, token) {
  return api(`/api/rooms/${code}`, { token })
}

export function startRoom(code, token) {
  return api(`/api/rooms/${code}/start`, { method: 'POST', token })
}

export function addRound(code, token, scores) {
  return api(`/api/rooms/${code}/rounds`, { method: 'POST', token, body: { scores } })
}

export function undoLast(code, token) {
  return api(`/api/rooms/${code}/rounds/last`, { method: 'DELETE', token })
}

export function endRoom(code, token) {
  return api(`/api/rooms/${code}/end`, { method: 'POST', token })
}
