import { useEffect, useState } from 'react'
import { api } from './api'
import type { ResponseDraft, Ticket } from './types'

export function DraftActions({ draft, busy, onApprove, onSend }: {
  draft: ResponseDraft
  busy: boolean
  onApprove: () => void
  onSend: () => void
}) {
  return <>
    {draft.approval_status === 'draft' && <button className="button secondary" disabled={busy} onClick={onApprove}>Approve draft</button>}
    {draft.approval_status === 'approved' && <button className="button primary" disabled={busy} onClick={onSend}>Publish to ticket</button>}
  </>
}

export function ResponseAssistantPage({ tickets, onPublished }: { tickets: Ticket[]; onPublished: () => void }) {
  const [ticketId, setTicketId] = useState(tickets[0]?.id ?? '')
  const [drafts, setDrafts] = useState<ResponseDraft[]>([])
  const [draftId, setDraftId] = useState(0)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const selected = tickets.find((ticket) => ticket.id === ticketId)
  const draft = drafts.find((item) => item.id === draftId)

  useEffect(() => {
    if (!ticketId) return
    let active = true
    setBusy(true)
    setError('')
    api.responseDrafts(ticketId).then((items) => {
      if (!active) return
      setDrafts(items)
      setDraftId(items[0]?.id ?? 0)
    }).catch((error: Error) => { if (active) setError(error.message) })
      .finally(() => { if (active) setBusy(false) })
    return () => { active = false }
  }, [ticketId])

  async function run(action: () => Promise<ResponseDraft>) {
    setBusy(true)
    setError('')
    try {
      const updated = await action()
      setDrafts((items) => [updated, ...items.filter((item) => item.id !== updated.id)])
      setDraftId(updated.id)
      if (updated.approval_status === 'sent') onPublished()
    } catch (error) {
      setError(String(error))
      // Another session may have invalidated this draft since it was loaded.
      await api.responseDrafts(ticketId).then(setDrafts).catch(() => undefined)
    } finally {
      setBusy(false)
    }
  }

  return <div className="response-assistant-layout">
    <div className="panel response-assistant-controls">
      <h2>Response workspace</h2>
      <p>New drafts use recent customer-visible conversation. Internal notes are excluded.</p>
      <label><span>Ticket</span><select aria-label="Ticket" value={ticketId} disabled={busy} onChange={(event) => {
        setTicketId(event.target.value)
        setDrafts([])
        setDraftId(0)
      }}>
        <option value="">Choose a ticket</option>
        {tickets.map((ticket) => <option value={ticket.id} key={ticket.id}>{ticket.id} · {ticket.subject}</option>)}
      </select></label>
      {selected && <p className="ticket-context">{selected.description}</p>}
      <button className="button primary" disabled={!selected || busy} onClick={() => void run(() => api.createResponseDraft(ticketId))}>Create draft</button>
      {drafts.length > 0 && <label><span>Saved drafts</span><select aria-label="Saved drafts" value={draftId} disabled={busy} onChange={(event) => setDraftId(Number(event.target.value))}>
        {drafts.map((item) => <option value={item.id} key={item.id}>{item.id} · {item.provider} · {item.approval_status}</option>)}
      </select></label>}
      {error && <div className="notice error" role="alert">{error}</div>}
    </div>
    <div className="panel response-draft-card">
      <h2>{draft ? `Draft ${draft.id}` : 'No draft selected'}</h2>
      {draft && <>
        <p>{draft.provider} · {draft.model_version} · {draft.approval_status}</p>
        <pre className="response-draft-body">{draft.body}</pre>
        <p>{draft.source_document_ids.length ? `Sources ${draft.source_document_ids.join(', ')}` : 'No qualifying source'}</p>
        {draft.approval_status === 'stale' && <p role="status">New customer information arrived. Create a fresh draft before approval or publication.</p>}
        <DraftActions draft={draft} busy={busy} onApprove={() => void run(() => api.approveResponseDraft(draft.id))}
          onSend={() => void run(() => api.sendResponseDraft(draft.id))} />
      </>}
    </div>
  </div>
}
