import { act, render, screen } from '@testing-library/react'
import { expect, test, vi } from 'vitest'
import App from './App'
import MetricCard from './MetricCard'
import { mockStream, prediction, price, timestamp } from '../tests/market'

test('dashboard renders stream values, status, forecast lifetime and disconnect', async () => {
  const clients = mockStream()
  vi.stubGlobal('ResizeObserver', class { observe() {} unobserve() {} disconnect() {} })
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: false }))
  await act(async () => { render(<App />) })
  expect(screen.getByText('Loading...')).toBeVisible()
  expect(screen.getByText('Awaiting prediction')).toBeVisible()
  expect(screen.getByLabelText('Database: unknown')).toBeVisible()
  const socket = clients[0]
  act(() => {
    socket.onopen()
    socket.sendFrame('market_price', price)
    socket.sendFrame('prediction', prediction)
    socket.sendFrame('market_stats', {
      symbol: price.symbol, timestamp, spread_bps: 2, momentum_60s_bps: -10, volatility_60s_bps: null,
    })
    socket.sendFrame('health', {
      market_feed: 'healthy', database: 'healthy', prediction_engine: 'unhealthy', backend_api: 'healthy',
    })
  })
  expect(screen.getByText('$92,100.12')).toBeVisible()
  expect(screen.getByText('+0.21%')).toBeVisible()
  expect(screen.getByText('0.0200%')).toBeVisible()
  expect(screen.getByText('-0.1000%')).toBeVisible()
  expect(screen.getByText('52.0%')).toBeVisible()
  expect(screen.getAllByText('5s forecast · Up')).toHaveLength(2)
  expect(screen.getByLabelText('Prediction Engine: unhealthy')).toBeVisible()
  act(() => vi.advanceTimersByTime(5000))
  expect(screen.getByText('Awaiting prediction')).toBeVisible()
  expect(screen.getByText('Awaiting forecast')).toBeVisible()
  act(() => socket.onclose())
  expect(screen.queryByText('$92,100.12')).toBeNull()
  expect(screen.getByLabelText('Market Feed: unknown')).toBeVisible()
})

test.each([[-1.25, '-1.25%'], [0, '0.00%'], [null, '-']] as const)(
  'formats change %s', (change, expected) => {
    render(<MetricCard value="$1" title="Bitcoin" change={change} />)
    expect(screen.getByText(expected)).toBeVisible()
  },
)
