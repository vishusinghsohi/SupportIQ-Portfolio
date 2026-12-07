import { expect, test, type Page } from '@playwright/test'

async function signIn(page: Page, account: string) {
  await page.goto('/')
  await page.getByLabel('Email', { exact: true }).fill(`${account}@supportiq-demo.com`)
  await page.getByLabel('Password', { exact: true }).fill(process.env.SUPPORTIQ_DEMO_PASSWORD || 'ChangeMe_LocalOnly')
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('button', { name: 'Sign out' })).toBeVisible()
}

async function navigate(page: Page, name: string) {
  await page.getByRole('navigation', { name: 'Main navigation' }).getByRole('button', { name, exact: true }).click()
}

test('customer intake through agent approval, publication, resolution and feedback', async ({ page }) => {
  const subject = `Duplicate annual billing charge ${Date.now()}`
  await signIn(page, 'customer')
  await navigate(page, 'Create Ticket')
  await page.getByLabel('Subject').fill(subject)
  await page.getByLabel('Description').fill('Two identical charges appear on our annual invoice. How can we request a refund?')
  await page.getByRole('button', { name: 'Submit ticket' }).click()
  const drawer = page.locator('.ticket-drawer')
  await expect(drawer.getByRole('heading', { name: subject })).toBeVisible()
  const ticketId = (await drawer.locator('.ticket-id').textContent())!
  await drawer.getByLabel('Comment', { exact: true }).fill('The invoice number is DEMO-001.')
  await drawer.getByRole('button', { name: 'Post comment' }).click()
  await expect(drawer.getByText('The invoice number is DEMO-001.')).toBeVisible()
  await drawer.getByRole('button', { name: 'Close ticket' }).click()
  await page.getByRole('button', { name: 'Sign out' }).click()
  await signIn(page, 'agent')
  await navigate(page, 'Ticket Inbox')
  await page.getByText(subject, { exact: true }).click()
  const priority = drawer.getByLabel('Confirm priority')
  if (await priority.isVisible()) await priority.selectOption('Medium')
  await drawer.getByRole('button', { name: 'Approve & assign' }).click()
  const agent = drawer.getByLabel('Assign to agent')
  const option = agent.locator('option').filter({ hasText: 'SupportIQ Agent' })
  await expect(option).toBeAttached()
  const agentValue = (await option.getAttribute('value'))!
  await agent.selectOption(agentValue)
  await expect(agent).toHaveValue(agentValue)
  const status = drawer.getByLabel('Status', { exact: true })
  await status.selectOption('In Progress')
  await expect(status).toHaveValue('In Progress')
  await drawer.getByRole('button', { name: 'Close ticket' }).click()
  await navigate(page, 'AI Response Assistant')
  await page.getByLabel('Ticket', { exact: true }).selectOption(ticketId)
  await page.getByRole('button', { name: 'Create draft' }).click()
  await expect(page.locator('.response-draft-card')).toContainText('retrieval-only-template')
  await expect(page.getByRole('button', { name: 'Publish to ticket' })).toHaveCount(0)
  await page.getByRole('button', { name: 'Approve draft' }).click()
  await page.getByRole('button', { name: 'Publish to ticket' }).click()
  await expect(page.locator('.response-draft-card')).toContainText('sent')
  await navigate(page, 'Ticket Inbox')
  await page.getByText(subject, { exact: true }).click()
  await status.selectOption('Resolved')
  await expect(status).toHaveValue('Resolved')
  await drawer.getByRole('button', { name: 'Close ticket' }).click()
  await page.getByRole('button', { name: 'Sign out' }).click()
  await signIn(page, 'customer')
  await navigate(page, 'Customer Portal')
  await page.getByText(subject, { exact: true }).click()
  await expect(drawer.getByText('Thank you for contacting support.', { exact: false })).toBeVisible()
  await drawer.getByLabel('Rating').selectOption('5')
  await drawer.getByLabel('Feedback (optional)').fill('Quick resolution.')
  await drawer.getByRole('button', { name: 'Submit feedback' }).click()
  await expect(drawer.getByText('Rating 5 of 5')).toBeVisible()
})

test('staff navigation and ticket CSV export', async ({ page }) => {
  await signIn(page, 'manager')
  for (const name of ['AI Triage', 'Departments', 'Agents', 'SLA Monitoring', 'Analytics', 'Knowledge Base',
    'AI Response Assistant', 'AI Performance', 'Business Impact', 'Audit Logs', 'Settings']) {
    await navigate(page, name)
    await expect(page.getByRole('heading', { name, exact: true, level: 1 })).toBeVisible()
  }
  await expect(page.getByRole('heading', { name: 'Active policies' })).toBeVisible()
  await navigate(page, 'Ticket Inbox')
  const download = page.waitForEvent('download')
  await page.getByRole('button', { name: /export/i }).click()
  expect((await download).suggestedFilename()).toBe('supportiq-tickets.csv')
})
