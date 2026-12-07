import { expect, test } from '@playwright/test'

test('beta product navigation, terms, privacy, and registration form', async ({ page }) => {
  await page.goto('/product')
  await expect(page.getByRole('heading', { name: 'Support decisions your team can stand behind.' })).toBeVisible()
  await page.getByText('Does AI send customer replies?').click()
  await expect(page.getByText('An agent must approve and separately publish each draft.', { exact: false })).toBeVisible()
  await page.getByRole('link', { name: 'Privacy', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Privacy notice' })).toBeVisible()
  await page.getByRole('link', { name: 'Terms', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Beta terms' })).toBeVisible()
  await page.getByRole('link', { name: 'Create an account', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Create your SupportIQ account' })).toBeVisible()
  await expect(page.getByLabel('Organization', { exact: true })).toBeVisible()
})

test('email action token stays usable after being removed from the address bar', async ({ page }) => {
  await page.goto('/account#register=fictional-test-token-long-enough-for-a-form', { waitUntil: 'domcontentloaded' })
  await expect(page.getByRole('heading', { name: 'Verify your email' })).toBeVisible()
  expect(page.url()).not.toContain('fictional-test-token')
  await expect(page.getByLabel('Choose a password')).toBeVisible()
})
