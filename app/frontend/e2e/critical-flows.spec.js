// Critical-path E2E tests for KGS customer storefront.
// Run with: npx playwright test (against local dev server or staging E2E_BASE_URL)
import { test, expect } from '@playwright/test'

test.describe('KGS Critical User Journeys', () => {
  test('homepage renders without horizontal overflow', async ({ page }) => {
    await page.goto('/')
    await expect(page).toHaveTitle(/Ketan General Stores/i)
    const hasOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth > window.innerWidth + 1
    )
    expect(hasOverflow).toBe(false)
  })

  test('search input accepts English and Marathi transliteration queries', async ({ page }) => {
    await page.goto('/')
    const search = page.locator('.nav-search-input').first()
    await expect(search).toBeVisible()
    await search.fill('sakhar')
    await page.waitForTimeout(400)
    await expect(search).toHaveValue('sakhar')
  })

  test('protected checkout route redirects unauthenticated users to login', async ({ page }) => {
    await page.goto('/confirm')
    await expect(page).toHaveURL(/\/login/)
  })

  test('legal and support routes render with proper document titles', async ({ page }) => {
    await page.goto('/faq')
    await expect(page).toHaveTitle(/FAQ/i)
    await page.goto('/privacy')
    await expect(page).toHaveTitle(/Privacy Policy/i)
    await page.goto('/refund-policy')
    await expect(page).toHaveTitle(/Refund Policy/i)
  })
})
