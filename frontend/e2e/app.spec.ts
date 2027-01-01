import { readFileSync } from 'node:fs'
import { expect, test, type Page } from '@playwright/test'
import { SESSIONS } from '../playwright.config'

/** Puts a user's refresh cookie in the browser, as the OAuth callback would. Each session works once. */
async function signIn(page: Page, who: 'owner' | 'settings' | 'admin') {
  const value = (JSON.parse(readFileSync(SESSIONS, 'utf8')) as Record<string, string>)[who]
  await page.context().addCookies([{ name: 'rt', value, url: 'http://localhost:4173', httpOnly: true, sameSite: 'Lax' }])
}

test('demo visitor goes from dashboard to portfolio, stock and summary', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(e.message))
  page.on('console', (m) => void (/Content Security Policy/i.test(m.text()) && errors.push(m.text())))
  await page.goto('/')
  await expect(page).toHaveURL(/\/login$/)
  await page.getByRole('button', { name: 'Try the demo' }).click()
  await expect(page.getByRole('heading', { name: 'Dashboard' })).toBeVisible()
  await expect(page.getByText('Portfolio value')).toBeVisible()

  await page.getByRole('link', { name: 'Open portfolio' }).click()
  await expect(page.getByRole('heading', { name: 'Long-term growth' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Add holding' })).toHaveCount(0) // read-only

  await page.getByRole('tab', { name: 'Risk' }).click()
  await expect(page.getByText('1-day VaR (99%)')).toBeVisible()
  await page.getByRole('radio', { name: 'Monte Carlo' }).click()
  await expect(page.getByText(/Simulates 10,000 days/)).toBeVisible()

  await page.getByRole('tab', { name: 'Summary' }).click()
  await page.getByRole('button', { name: 'Explain my portfolio' }).click()
  await expect(page.getByText(/This is a standard summary/)).toBeVisible()
  await expect(page.getByText(/2 of 3 summaries left today/)).toBeVisible()

  await page.getByRole('tab', { name: 'Holdings' }).click()
  await page.getByRole('link', { name: 'AAPL' }).click()
  await expect(page.getByRole('heading', { name: /AAPL/ })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Why this signal' })).toBeVisible()
  await expect(page.getByRole('link', { name: /Apple beats expectations/ })).toHaveAttribute('rel', /noopener/)

  // The session survives a reload, and ends on sign-out
  await page.reload()
  await expect(page.getByRole('heading', { name: 'Model reality check' })).toBeVisible()
  await page.getByRole('button', { name: /account menu/i }).click()
  await page.getByRole('menuitem', { name: 'Sign out' }).click()
  await expect(page).toHaveURL(/\/login$/)
  await page.goto('/portfolios')
  await expect(page).toHaveURL(/\/login$/)
  expect(errors).toEqual([])
})

test('signed-in user creates a portfolio and adds, edits and removes a holding', async ({ page }) => {
  await signIn(page, 'owner')
  await page.goto('/')
  await expect(page.getByText('Create your first portfolio')).toBeVisible()
  await page.getByRole('button', { name: 'New portfolio' }).click()
  await page.getByRole('button', { name: 'Create' }).click()
  await expect(page.getByText('Give it a name')).toBeVisible()
  await page.getByLabel('Name').fill('Retirement')
  await page.getByRole('button', { name: 'Create' }).click()
  await expect(page.getByRole('heading', { name: 'Retirement' })).toBeVisible()

  await page.getByRole('button', { name: 'Add your first holding' }).click()
  const dialog = page.getByRole('dialog')
  await dialog.getByRole('combobox').fill('micros')
  await page.getByRole('option', { name: /MSFT/ }).click()
  await dialog.getByLabel('Quantity').fill('-2')
  await dialog.getByLabel('Average cost per share').fill('90')
  await dialog.getByRole('button', { name: 'Add', exact: true }).click()
  await expect(dialog.getByText('Must be more than 0')).toBeVisible()
  await dialog.getByLabel('Quantity').fill('2')
  await dialog.getByRole('button', { name: 'Add', exact: true }).click()
  await expect(page.getByRole('row', { name: /MSFT/ })).toContainText('$90.00')

  await page.getByRole('button', { name: 'Edit MSFT' }).click()
  await page.getByLabel('Quantity').fill('5')
  await page.getByRole('button', { name: 'Save' }).click()
  await expect(page.getByRole('row', { name: /MSFT/ }).getByRole('cell').nth(1)).toHaveText(/5$/)

  await page.getByRole('button', { name: 'Remove MSFT' }).click()
  await page.getByRole('button', { name: 'Remove', exact: true }).click()
  await expect(page.getByText('No holdings yet')).toBeVisible()
  await page.reload()
  await expect(page.getByText('No holdings yet')).toBeVisible()
})

test('user follows a stock, then deletes the account', async ({ page }) => {
  await signIn(page, 'settings')
  await page.goto('/watchlist')
  await page.getByRole('combobox', { name: 'Add a stock to your watchlist' }).fill('TSLA')
  await page.getByRole('option', { name: /TSLA/ }).click()
  await expect(page.getByRole('row', { name: /TSLA/ })).toBeVisible()

  await page.goto('/admin')
  await expect(page.getByRole('heading', { name: 'Dashboard' })).toBeVisible() // not an admin

  await page.goto('/settings')
  await page.getByRole('button', { name: 'Delete my account' }).click()
  await page.getByRole('alertdialog').getByRole('button', { name: 'Delete my account' }).click()
  await expect(page).toHaveURL(/\/login$/)
  await page.goto('/')
  await expect(page).toHaveURL(/\/login$/)
})

test('admin sees job status and can queue a job', async ({ page }) => {
  await signIn(page, 'admin')
  await page.goto('/admin')
  await expect(page.getByRole('heading', { name: 'Scheduled jobs' })).toBeVisible()
  await page.getByRole('button', { name: 'Run Cleanup now' }).click()
  await expect(page.getByText('Queued').first()).toBeVisible()
})

test('pages fit a phone screen', async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 740 })
  await page.goto('/login')
  await page.getByRole('button', { name: 'Try the demo' }).click()
  await expect(page.getByText('Portfolio value')).toBeVisible()
  for (const path of ['/', '/portfolios', '/watchlist', '/stocks/AAPL', '/model-card']) {
    await page.goto(path)
    await page.waitForLoadState('networkidle')
    expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth), path).toBeLessThanOrEqual(0)
  }
})

test('every host sends the content security policy these tests ran under', async ({ request }) => {
  const policy = (await request.get('/')).headers()['content-security-policy']
  expect(policy).toContain("script-src 'self'")
  for (const file of ['../security-headers.conf', '../vercel.json']) {
    expect(readFileSync(new URL(file, import.meta.url), 'utf8'), file).toContain(policy)
  }
})
