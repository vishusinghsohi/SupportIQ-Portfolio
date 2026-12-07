import { useEffect, useState, type FormEvent } from 'react'
import { api, clearAuthToken, type Identity } from './api'

type Action = 'invite' | 'create' | 'delete' | 'knowledge' | 'department' | 'sla'

export function WorkspaceAdmin({ user, onKnowledge }: { user: Identity; onKnowledge: () => void }) {
  const [organizations, setOrganizations] = useState<Awaited<ReturnType<typeof api.organizations>>>([])
  const [panel, setPanel] = useState<Action>()
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)
  const admin = user.roles.includes('administrator')
  const knowledgeWriter = admin || user.roles.includes('support_manager')

  useEffect(() => {
    let mounted = true
    api.organizations().then((result) => { if (mounted) setOrganizations(result) })
      .catch(() => { if (mounted) setMessage('Could not load your workspaces.') })
    return () => { mounted = false }
  }, [])

  async function run(work: () => Promise<void>) {
    setBusy(true)
    setMessage('')
    try { await work() }
    catch (error) { setMessage(error instanceof Error ? error.message : 'The request could not be completed.') }
    finally { setBusy(false) }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const values = new FormData(event.currentTarget)
    const field = (name: string) => String(values.get(name) ?? '')
    void run(async () => {
      if (panel === 'invite') {
        await api.invite(field('email'), field('role'))
        setMessage('Invitation sent.')
      } else if (panel === 'create') {
        await api.createOrganization(field('name'))
        setOrganizations(await api.organizations())
        setMessage('Workspace created.')
      } else if (panel === 'knowledge') {
        await api.createKnowledge(field('title'), field('category'), field('content'))
        onKnowledge()
        setMessage('Article saved.')
      } else if (panel === 'department') {
        await api.createDepartment(field('name'))
        setMessage('Department created.')
      } else if (panel === 'sla') {
        await api.changeSla(field('priority'), Number(field('hours')))
        setMessage('First-response target saved.')
      } else if (panel === 'delete') {
        await api.deleteAccount(field('password'))
        clearAuthToken()
        window.location.assign('/app')
      }
      setPanel(undefined)
    })
  }

  return <section className="panel information-panel">
    <h2>Workspace and account</h2>
    {message && <p role="status">{message}</p>}
    {organizations.length > 0 && <label>Active workspace <select value={user.organization_id ?? ''} disabled={busy}
      onChange={(event) => {
        const workspace = Number(event.target.value)
        void run(async () => { await api.selectOrganization(workspace); window.location.reload() })
      }}>
      {organizations.map((organization) => <option key={organization.id} value={organization.id}>{organization.name}</option>)}
    </select></label>}
    <div className="heading-actions">
      <button type="button" className="button secondary" onClick={() => setPanel('create')}>Create organization</button>
      {admin && <button type="button" className="button secondary" onClick={() => setPanel('invite')}>Invite a member</button>}
      {knowledgeWriter && <button type="button" className="button secondary" onClick={() => setPanel('knowledge')}>Add knowledge article</button>}
      {admin && <button type="button" className="button secondary" onClick={() => setPanel('department')}>Add department</button>}
      {admin && <button type="button" className="button secondary" onClick={() => setPanel('sla')}>Set first-response target</button>}
      <button type="button" className="button secondary" onClick={() => setPanel('delete')}>Delete my account</button>
    </div>
    {panel && <form key={panel} className="conversation-form" onSubmit={submit}>
      {panel === 'create' && <label>Organization name<input name="name" required minLength={2} maxLength={100} /></label>}
      {panel === 'invite' && <>
        <label>Invitee email<input name="email" type="email" required /></label>
        <label>Workspace role<select name="role"><option value="support_agent">Support agent</option>
          <option value="support_manager">Support manager</option><option value="customer">Customer</option>
          <option value="administrator">Administrator</option></select></label>
      </>}
      {panel === 'knowledge' && <>
        <label>Article title<input name="title" required maxLength={200} /></label>
        <label>Category<input name="category" required maxLength={80} /></label>
        <label>Policy content<textarea name="content" required minLength={20} maxLength={15000} /></label>
      </>}
      {panel === 'department' && <label>Department name<input name="name" required minLength={2} maxLength={80} /></label>}
      {panel === 'sla' && <>
        <label>Priority<select name="priority"><option>High</option><option>Medium</option><option>Low</option></select></label>
        <label>First-response target in hours<input name="hours" type="number" min={1} max={720} required /></label>
        <p>Critical incidents retain the one-hour target.</p>
      </>}
      {panel === 'delete' && <>
        <p>This permanently removes your sign-in identity. Workspace ticket retention follows your organization’s policy.</p>
        <label>Confirm password<input type="password" name="password" autoComplete="current-password" required /></label>
      </>}
      <div className="heading-actions">
        <button className="button primary" type="submit" disabled={busy}>{panel === 'delete' ? 'Confirm account deletion' : 'Submit'}</button>
        <button className="button secondary" type="button" disabled={busy} onClick={() => setPanel(undefined)}>Cancel</button>
      </div>
    </form>}
  </section>
}
