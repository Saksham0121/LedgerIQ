import { expect, test } from '@playwright/test'

test('sign in, load the demo company, analyse it and open the riskiest case', async ({ page }) => {
  await page.goto('/')

  // With AUTH_REQUIRED=false the app opens without a login page.
  const email = page.getByLabel('Email')
  await expect(email.or(page.getByRole('heading', { name: 'Overview' }))).toBeVisible()
  if (await email.isVisible()) {
    const { E2E_EMAIL, E2E_PASSWORD } = process.env
    if (!E2E_EMAIL || !E2E_PASSWORD) throw new Error('Set E2E_EMAIL and E2E_PASSWORD to sign in')
    await email.fill(E2E_EMAIL)
    await page.getByLabel('Password').fill(E2E_PASSWORD)
    await page.getByRole('button', { name: 'Sign in', exact: true }).click()
    await expect(page.getByRole('heading', { name: 'Overview' })).toBeVisible()
  }

  await page.goto('/datasets')
  await page.getByRole('button', { name: 'Load demo data' }).click()
  await expect(page.getByText('Done', { exact: true })).toBeVisible({ timeout: 120_000 })

  await page.getByRole('button', { name: 'Run analysis' }).click()
  await page.waitForURL((url) => url.pathname === '/', { timeout: 180_000 }) // opens the overview when done
  await expect(page.getByText('Start here: top 5 cases')).toBeVisible()

  const top = page.locator('a[href^="/cases/"]').first()
  const title = (await top.textContent())?.trim() ?? ''
  await top.click()
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
  await expect(page.getByText('What the checks found')).toBeVisible()
  expect(title.length).toBeGreaterThan(0)
})
