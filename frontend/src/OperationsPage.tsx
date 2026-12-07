import { useEffect, useState } from 'react'
import { api } from './api'
import type { Dashboard, Ticket } from './types'

export function OperationsPage({ page, dashboard, tickets }: { page: string; dashboard: Dashboard | null; tickets: Ticket[] }) {
  const [agents, setAgents] = useState<Awaited<ReturnType<typeof api.agents>>>([])
  const [departments, setDepartments] = useState<Awaited<ReturnType<typeof api.departments>>>([])
  const [policy, setPolicy] = useState<Awaited<ReturnType<typeof api.policy>> | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    let active = true
    setError('')
    async function read() {
      try {
        if (page === 'Agents') {
          const data = await api.agents()
          if (active) setAgents(data)
        } else if (page === 'Departments') {
          const data = await api.departments()
          if (active) setDepartments(data)
        } else if (page === 'Settings') {
          const data = await api.policy()
          if (active) setPolicy(data)
        }
      } catch (error) {
        if (active) setError(String(error))
      }
    }
    void read()
    return () => { active = false }
  }, [page, dashboard])

  const open = tickets.filter((ticket) => !['Resolved', 'Closed'].includes(ticket.status))
  return <div className="panel information-panel">
    {error && <p role="alert">{error}</p>}
    {page === 'Departments' && <><h2>Department queues</h2><ul>
      {departments.map((department) => <li key={department.id}>{department.name} · {open.filter((ticket) => ticket.department === department.name).length} open</li>)}
      <li>Unassigned · {open.filter((ticket) => ticket.department === 'Unassigned').length} open</li>
    </ul></>}
    {page === 'Agents' && <><h2>Agent roster</h2><ul>
      {agents.map((agent) => <li key={agent.id}>{agent.name} · {agent.department} · {open.filter((ticket) => ticket.assigned_agent_id === agent.id).length} open · {agent.is_available ? 'Available' : 'Unavailable'}</li>)}
    </ul></>}
    {page === 'AI Performance' && dashboard && <><h2>Review and validation</h2><dl>
      <dt>Eligible at intake</dt><dd>{dashboard.ai_automation_coverage}%</dd>
      <dt>Human overrides</dt><dd>{dashboard.human_override_rate}% of completed reviews</dd>
      <dt>Operational category accuracy</dt><dd>{dashboard.classification_accuracy_note}</dd>
    </dl></>}
    {page === 'Settings' && <><h2>Active policies</h2><p>Read-only. Deployment settings are managed by the operator.</p>
      {policy && <dl>
        <dt>Response provider</dt><dd>{policy.provider === 'none' ? 'Retrieval only' : policy.provider}</dd>
        <dt>Semantic search</dt><dd>{policy.semantic_search ? 'Enabled' : 'Off'}</dd>
        <dt>Fallback review threshold</dt><dd>{Math.round(policy.review_threshold * 100)}%</dd>
        {Object.entries(policy.sla).map(([priority, hours]) => <div key={priority}><dt>{priority} first response</dt><dd>{hours} hours</dd></div>)}
      </dl>}
    </>}
  </div>
}
