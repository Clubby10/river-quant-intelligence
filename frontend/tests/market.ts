import { vi } from 'vitest'
import type { Prediction } from '../src/types/market'

export const now = Date.parse('2026-02-01T01:02:03Z')
export const timestamp = new Date(now).toISOString()
export const price = { symbol: 'BTC/USD', price: 92100.12, timestamp, change_10m_pct: 0.21 }
export const prediction: Prediction = {
  symbol: 'BTC/USD',
  direction: 'Up',
  prediction_time: timestamp,
  horizon_end: new Date(now + 5000).toISOString(),
  probabilities: { up: 0.52, neutral: 0.31, down: 0.17 },
}

export function mockStream() {
  vi.useFakeTimers()
  vi.setSystemTime(now)
  const clients: Socket[] = []
  class Socket {
    url: string
    constructor(url: string) {
      this.url = url
      clients.push(this)
    }
    onopen = () => {}
    onclose = () => {}
    onerror = () => {}
    onmessage = (_event: { data: string }) => {}
    sendFrame(type: string, data: unknown) {
      this.onmessage({ data: JSON.stringify({ type, data }) })
    }
    close = vi.fn()
  }
  vi.stubGlobal('WebSocket', Socket)
  return clients
}
