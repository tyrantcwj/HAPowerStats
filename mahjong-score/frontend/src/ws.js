export function connectRoom(code, token, { onSnapshot, onAuthError }) {
  let closed = false
  let socket = null
  let timer = null
  let delay = 800

  function url() {
    const proto = location.protocol === 'https:' ? 'wss' : 'ws'
    return `${proto}://${location.host}/ws/rooms/${code}?token=${encodeURIComponent(token)}`
  }

  function connect() {
    if (closed) return
    socket = new WebSocket(url())
    socket.addEventListener('open', () => {
      delay = 800
    })
    socket.addEventListener('message', (event) => {
      try {
        const payload = JSON.parse(event.data)
        if (payload.type === 'snapshot' && payload.room) {
          onSnapshot(payload.room)
        }
      } catch {
        /* ignore malformed frames */
      }
    })
    socket.addEventListener('close', (event) => {
      if (closed) return
      if (event.code === 4401) {
        onAuthError?.()
        return
      }
      timer = setTimeout(connect, delay)
      delay = Math.min(delay * 1.6, 8000)
    })
  }

  connect()

  return () => {
    closed = true
    if (timer) clearTimeout(timer)
    if (socket && socket.readyState <= 1) socket.close()
  }
}
