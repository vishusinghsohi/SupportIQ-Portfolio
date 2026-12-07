import { useState } from 'react'
import { api } from './api'
import type { Ticket } from './types'

export type ReviewChanges = { priority?: string; department?: string; note?: string }

export function ReviewControls({ ticket, onReview }: {
  ticket: Ticket
  onReview: (ticket: Ticket, action: 'approve' | 'override', changes?: ReviewChanges) => Promise<void>
}) {
  const [editing, setEditing] = useState(false)
  const [priority, setPriority] = useState<string>(ticket.priority_confirmation_required ? '' : ticket.priority)
  const [department, setDepartment] = useState(ticket.recommended_department ?? ticket.department)
  const [note, setNote] = useState('')
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)
  const [departments, setDepartments] = useState<Array<{ id: number; name: string }>>([])

  async function review(action: 'approve' | 'override') {
    setSaving(true)
    setError('')
    try {
      const changes = action === 'override'
        ? { priority, department, note: note.trim() }
        : ticket.priority_confirmation_required ? { priority } : undefined
      await onReview(ticket, action, changes)
    } catch (error) {
      setError(String(error))
    } finally {
      setSaving(false)
    }
  }

  return <div className="conversation-form">
    {error && <p role="alert">{error}</p>}
    {(editing || ticket.priority_confirmation_required) && <label>
      {ticket.priority_confirmation_required ? 'Confirm priority' : 'Revised priority'}
      <select value={priority} onChange={(event) => setPriority(event.target.value)}>
        {ticket.priority_confirmation_required && <option value="" disabled>Select priority after reviewing the ticket</option>}
        {['Critical', 'High', 'Medium', 'Low'].map((value) => <option key={value}>{value}</option>)}
      </select>
    </label>}
    {ticket.priority_confirmation_required && priority === 'Critical' && !editing && <p>Confirming Critical routes the ticket to Incident Management.</p>}
    {editing && <>
      <label>Revised department<select value={department} onChange={(event) => setDepartment(event.target.value)}>
        {departments.map((item) => <option key={item.id}>{item.name}</option>)}
      </select></label>
      <label>Override reason<textarea value={note} maxLength={500} onChange={(event) => setNote(event.target.value)} /></label>
    </>}
    <div className="review-footer">
      {editing ? <button className="button secondary" disabled={saving || !priority || !note.trim() || !departments.length} onClick={() => void review('override')}>Save override</button>
        : <button className="button secondary" disabled={saving} onClick={() => {
          setEditing(true)
          void api.departments().then(setDepartments).catch((error: Error) => setError(error.message))
        }}>Override</button>}
      <button className="button primary" disabled={saving || editing || (ticket.priority_confirmation_required && !priority)} onClick={() => void review('approve')}>Approve &amp; assign</button>
    </div>
  </div>
}
