import React, { useEffect, useState, type FormEvent } from 'react'
import { api } from './api'
import type { Feedback, TicketComment, TicketStatus } from './types'

export function TicketConversation({ ticketId, status, staff, onReply }: {
  ticketId: string
  status: TicketStatus
  staff: boolean
  onReply: () => void
}) {
  const [comments, setComments] = useState<TicketComment[]>([])
  const [feedback, setFeedback] = useState<Feedback | null>(null)
  const [body, setBody] = useState('')
  const [visibility, setVisibility] = useState<'public' | 'internal'>('public')
  const [rating, setRating] = useState(5)
  const [feedbackText, setFeedbackText] = useState('')
  const [busy, setBusy] = useState(false)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    let active = true
    Promise.all([api.comments(ticketId), api.feedback(ticketId)]).then(([notes, score]) => {
      if (active) {
        setComments(notes)
        setFeedback(score)
      }
    }).catch((error: Error) => { if (active) setError(error.message) })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [ticketId])

  async function addComment(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    setError('')
    try {
      const note = await api.addComment(ticketId, body.trim(), visibility)
      setComments((current) => [...current, note])
      setBody('')
      onReply()
    } catch (error) {
      setError(String(error))
    } finally {
      setBusy(false)
    }
  }

  async function submitFeedback(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    setError('')
    try {
      setFeedback(await api.submitFeedback(ticketId, rating, feedbackText.trim() || null))
    } catch (error) {
      setError(String(error))
    } finally {
      setBusy(false)
    }
  }

  return <section className="drawer-section">
    <h3>Ticket conversation</h3>
    {loading && <p>Loading conversation…</p>}
    {error && <p role="alert">{error}</p>}
    <ul className="conversation-list">
      {comments.map((comment) => <li key={comment.id}>
        <strong>{comment.author}</strong> · {comment.visibility === 'internal' ? 'Internal note' : 'Customer-visible'}
        <p>{comment.body}</p>
      </li>)}
    </ul>
    <form className="conversation-form" onSubmit={addComment}>
      <label>Comment<textarea value={body} onChange={(event) => setBody(event.target.value)} maxLength={2000} required /></label>
      {staff && <label>Visibility<select value={visibility} onChange={(event) => setVisibility(event.target.value === 'internal' ? 'internal' : 'public')}>
        <option value="public">Customer-visible reply</option>
        <option value="internal">Internal note</option>
      </select></label>}
      <button className="button secondary" disabled={busy || !body.trim()}>Post comment</button>
    </form>
    {feedback ? <div><h3>Resolution feedback</h3><p>Rating {feedback.rating} of 5</p>{feedback.comment && <p>{feedback.comment}</p>}</div>
      : !staff && !loading && ['Resolved', 'Closed'].includes(status) && <form className="conversation-form" onSubmit={submitFeedback}>
        <h3>Resolution feedback</h3>
        <label>Rating<select value={rating} onChange={(event) => setRating(Number(event.target.value))}>
          {[1, 2, 3, 4, 5].map((value) => <option key={value} value={value}>{value}</option>)}
        </select></label>
        <label>Feedback (optional)<textarea maxLength={2000} value={feedbackText} onChange={(event) => setFeedbackText(event.target.value)} /></label>
        <button className="button secondary" disabled={busy}>Submit feedback</button>
      </form>}
  </section>
}
