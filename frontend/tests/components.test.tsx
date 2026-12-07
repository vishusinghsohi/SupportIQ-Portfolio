import { afterEach, test } from 'node:test'
import assert from 'node:assert/strict'
import React from 'react'
import { JSDOM } from 'jsdom'
import type { ResponseDraft, Ticket } from '../src/types'

const dom = new JSDOM('<!doctype html><body></body>', { url: 'http://localhost/' })
Object.assign(globalThis, { window: dom.window, document: dom.window.document, HTMLElement: dom.window.HTMLElement })
const { cleanup, render, screen } = await import('@testing-library/react')
const { default: userEvent } = await import('@testing-library/user-event')
const { DraftActions } = await import('../src/ResponseAssistant')
const { ReviewControls } = await import('../src/ReviewControls')
afterEach(cleanup)

const sample: ResponseDraft = {
  id: 1, ticket_id: 'SUP-1', provider: 'ollama', model_version: 'test',
  body: 'Draft', source_document_ids: ['KB-002'], approval_status: 'draft',
  created_at: '2026-12-03T12:00:00Z', approved_at: null,
}

test('draft only exposes approval and calls the approval handler', async () => {
  let approvals = 0
  const user = userEvent.setup()
  render(<DraftActions draft={sample} busy={false} onApprove={() => { approvals++ }} onSend={() => assert.fail()} />)
  assert.equal(screen.queryByRole('button', { name: 'Publish to ticket' }), null)
  await user.click(screen.getByRole('button', { name: 'Approve draft' }))
  assert.equal(approvals, 1)
})

test('only approved drafts expose publication', async () => {
  let published = 0
  const user = userEvent.setup()
  const { rerender } = render(<DraftActions draft={{ ...sample, approval_status: 'approved' }} busy={false}
    onApprove={() => assert.fail()} onSend={() => { published++ }} />)
  await user.click(screen.getByRole('button', { name: 'Publish to ticket' }))
  assert.equal(published, 1)
  for (const status of ['blocked', 'unsupported', 'sent']) {
    rerender(<DraftActions draft={{ ...sample, approval_status: status }} busy={false} onApprove={() => {}} onSend={() => {}} />)
    assert.equal(screen.queryByRole('button'), null)
  }
})

test('priority review starts unselected and sends only the explicit priority', async () => {
  const ticket = {
    id: 'SUP-1', priority: 'High', priority_confirmation_required: true,
    recommended_priority: 'Low', recommended_department: 'Technical Support', department: 'Unassigned',
  } as Ticket
  const user = userEvent.setup()
  const calls: unknown[] = []
  render(<ReviewControls ticket={ticket} onReview={async (_ticket, action, changes) => { calls.push([action, changes]) }} />)
  const confirm = screen.getByRole('button', { name: 'Approve & assign' }) as HTMLButtonElement
  assert.equal(confirm.disabled, true)
  await user.selectOptions(screen.getByRole('combobox', { name: 'Confirm priority' }), 'Critical')
  await user.click(confirm)
  assert.deepEqual(calls, [['approve', { priority: 'Critical' }]])
})
