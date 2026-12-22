import { act, renderHook } from '@testing-library/react'
import { expect, test, vi } from 'vitest'
import { mockStream, prediction, price } from '../../tests/market'
import { useMarketStream } from './useMarketStream'

test('reconnects with bounded exponential delay and resets on success', () => {
  const clients = mockStream()
  const { result, unmount } = renderHook(useMarketStream)
  expect(clients[0].url).toMatch(/^ws:.*\/ws\/market$/)
  for (const delay of [1000, 2000, 4000, 8000, 16000, 30000, 30000]) {
    const count = clients.length
    act(() => clients[count - 1].onclose())
    expect(result.current.connectionStatus).toBe('disconnected')
    act(() => vi.advanceTimersByTime(delay - 1))
    expect(clients).toHaveLength(count)
    act(() => vi.advanceTimersByTime(1))
    expect(clients).toHaveLength(count + 1)
  }
  const current = clients.at(-1)!
  act(() => current.onopen())
  expect(result.current.connectionStatus).toBe('connected')
  act(() => current.onclose())
  act(() => vi.advanceTimersByTime(1000))
  expect(clients).toHaveLength(9)
  act(() => clients[8].onclose())
  unmount()
  expect(clients[8].close).toHaveBeenCalled()
  act(() => vi.advanceTimersByTime(30000))
  expect(clients).toHaveLength(9)
})

test('invalid frames preserve valid data and source errors only clear that source', () => {
  const clients = mockStream()
  const { result } = renderHook(useMarketStream)
  const socket = clients[0]
  vi.spyOn(console, 'error').mockImplementation(() => {})
  act(() => {
    socket.sendFrame('market_price', price)
    socket.sendFrame('prediction', prediction)
    socket.onmessage({ data: 'bad JSON' })
    socket.sendFrame('market_price', { ...price, price: -1 })
    socket.sendFrame('prediction', { ...prediction, probabilities: { up: 1, neutral: 1, down: 0 } })
  })
  expect(result.current.price).toEqual(price)
  expect(result.current.prediction).toEqual(prediction)
  act(() => socket.onmessage({ data: JSON.stringify({ type: 'error', source: 'prediction', detail: 'expired' }) }))
  expect(result.current.prediction).toBeNull()
  expect(result.current.price).toEqual(price)
  act(() => socket.onerror())
  expect(result.current.price).toBeNull()
  expect(result.current.connectionStatus).toBe('error')
})
