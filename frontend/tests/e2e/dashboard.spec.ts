import { test, expect } from '@playwright/test'

test('market feed reaches the dashboard and produces an active five-second forecast', async ({ page }) => {
  test.setTimeout(110000)
  const url = process.env.RQI_TEST_DASHBOARD
  if (!url) throw new Error('Run make test-e2e to provide the isolated stack')
  const errors: string[] = []
  page.on('pageerror', error => errors.push(error.message))
  await page.goto(url)
  await expect(page.getByLabel('Market Feed: healthy')).toBeVisible({ timeout: 15000 })
  await expect(page.locator('.price-content p')).toHaveText(/^\$80,0\d\d\.00$/)
  await expect(page.locator('.chart-card svg').first()).toBeVisible({ timeout: 10000 })
  await expect(page.locator('.prediction-subtitle')).toHaveText(
    /^5s forecast · (Up|Neutral|Down)$/, { timeout: 85000 },
  )
  await expect(page.getByLabel('Prediction Engine: healthy')).toBeVisible({ timeout: 10000 })
  expect(errors).toEqual([])
})
