import { act, renderHook } from '@testing-library/react'
import { expect, test, vi } from 'vitest'
import { now, price } from '../../tests/market'
import { usePriceHistory } from './usePriceHistory'
import type { MarketPrice } from '../types/market'

test('orders seconds, protects confirmed trades, and evicts old points', async () => {
  vi.useFakeTimers()
  vi.setSystemTime(now)
  const history = {
    symbol: price.symbol, seconds: 300,
    points: [1, 300, 301].map(age => ({ timestamp: new Date(now - age * 1000).toISOString(), price: age })),
  }
  const fetcher = vi.fn().mockResolvedValue({ ok: true, json: async () => history })
  vi.stubGlobal('fetch', fetcher)
  const { result, rerender, unmount } = renderHook(
    (item: MarketPrice | null) => usePriceHistory(item), { initialProps: null as MarketPrice | null },
  )
  await act(async () => {})
  expect(result.current.points.map(p => p.price)).toEqual([300, 1])
  rerender({ ...price, timestamp: history.points[0].timestamp })
  expect(result.current.points.at(-1)?.price).toBe(1)
  rerender(price)
  rerender({ ...price, price: 120.5, timestamp: new Date(now + 500).toISOString() })
  rerender({ ...price, price: 999.0, timestamp: new Date(now + 500).toISOString() })
  act(() => vi.advanceTimersByTime(1000))
  expect(result.current.points.map(p => p.price)).toEqual([1, 120.5])
  unmount()
  expect(fetcher.mock.calls[0][1].signal.aborted).toBe(true)
  act(() => vi.advanceTimersByTime(60000))
  expect(fetcher).toHaveBeenCalledTimes(1)
})

test('bad history is reported and retried', async () => {
  vi.useFakeTimers()
  const fetcher = vi.fn().mockResolvedValueOnce({ ok: true, json: async () => ({}) })
    .mockResolvedValueOnce({ ok: true, json: async () => ({ symbol: price.symbol, seconds: 300, points: [] }) })
  vi.stubGlobal('fetch', fetcher)
  const { result } = renderHook(() => usePriceHistory(null))
  await act(async () => {})
  expect(result.current.error).toBe('Historical prices unavailable')
  await act(async () => { await vi.advanceTimersByTimeAsync(30000) })
  expect(fetcher).toHaveBeenCalledTimes(2)
  expect(result.current.error).toBeNull()
})
