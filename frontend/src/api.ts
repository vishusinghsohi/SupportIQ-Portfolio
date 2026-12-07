import type { AuditLog, Dashboard, KnowledgeBaseDocument, NewTicket, ResponseDraft, Ticket, TicketComment, Feedback } from './types'

const API_BASE = import.meta.env?.VITE_API_BASE ?? '/api'
const TOKEN_KEY = 'supportiq_access_token'

export type Identity = { id: number; email: string; full_name: string; roles: string[]; organization_id: number | null; organization_name: string | null; portfolio_workspace?: boolean; customer_email?: string | null }

export class ApiError extends Error {
  status: number

  constructor(message: string, status: number) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

export function hasAuthToken(): boolean {
  return Boolean(window.localStorage.getItem(TOKEN_KEY))
}

export function clearAuthToken(): void {
  window.localStorage.removeItem(TOKEN_KEY)
}

async function getJson<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers)
  if (!headers.has('Content-Type')) headers.set('Content-Type', 'application/json')
  const token = window.localStorage.getItem(TOKEN_KEY)
  if (token) headers.set('Authorization', `Bearer ${token}`)
  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers,
  })
  if (!response.ok) {
    const payload = await response.json().catch(() => null)
    const detail = typeof payload?.detail === 'string' ? payload.detail : `Request failed with status ${response.status}`
    throw new ApiError(detail, response.status)
  }
  return response.status === 204 ? (undefined as T) : response.json() as Promise<T>
}

export const api = {
  login: async (payload: { email: string; password: string }) => {
    const result = await getJson<{ access_token: string | null; token_type: string; expires_in_minutes: number; user: Identity }>('/auth/login', {
      method: 'POST',
      body: JSON.stringify(payload),
    })
    if (result.access_token) window.localStorage.setItem(TOKEN_KEY, result.access_token)
    else clearAuthToken()
    return result
  },
  me: () => getJson<Identity>('/auth/me'),
  authOptions: () => getJson<{ registration: boolean; password_recovery: boolean }>('/auth/options'),
  switchPortfolioView: async (view: 'customer' | 'agent') => {
    const result = await getJson<{ access_token: string | null; user: Identity }>('/auth/portfolio-view', {
      method: 'POST', body: JSON.stringify({ view }),
    })
    if (result.access_token) window.localStorage.setItem(TOKEN_KEY, result.access_token)
    else clearAuthToken()
    return result.user
  },
  logout: () => getJson<void>('/auth/logout', { method: 'POST' }),
  register: (email: string, name: string, organization: string) =>
    getJson('/auth/register', { method: 'POST', body: JSON.stringify({ email, name, organization }) }),
  verifyEmail: (token: string, password: string) =>
    getJson<void>('/auth/verify-email', { method: 'POST', body: JSON.stringify({ token, password }) }),
  requestReset: (email: string) => getJson('/auth/password-reset', { method: 'POST', body: JSON.stringify({ email }) }),
  confirmReset: (token: string, password: string) =>
    getJson<void>('/auth/password-reset/confirm', { method: 'POST', body: JSON.stringify({ token, password }) }),
  acceptInvitation: (token: string, name: string, password: string) =>
    getJson<void>('/auth/invitations/accept', { method: 'POST', body: JSON.stringify({ token, name, password }) }),
  invite: (email: string, role: string) =>
    getJson('/organizations/invitations', { method: 'POST', body: JSON.stringify({ email, role }) }),
  createOrganization: (name: string) => getJson('/organizations', { method: 'POST', body: JSON.stringify({ name }) }),
  organizations: () => getJson<Array<{ id: number; name: string; role: string; active: boolean }>>('/organizations'),
  selectOrganization: async (organization_id: number) => {
    const result = await getJson<{ access_token: string | null; user: Identity }>('/organizations/select', {
      method: 'POST', body: JSON.stringify({ organization_id }),
    })
    if (result.access_token) window.localStorage.setItem(TOKEN_KEY, result.access_token)
    return result.user
  },
  deleteAccount: (password: string) =>
    getJson<void>('/auth/account', { method: 'DELETE', body: JSON.stringify({ password }) }),
  createKnowledge: (title: string, category: string, content: string) =>
    getJson('/knowledge-base', { method: 'POST', body: JSON.stringify({ title, category, content }) }),
  dashboard: () => getJson<Dashboard>('/dashboard'),
  policy: () => getJson<{ provider: string; semantic_search: boolean; review_threshold: number; sla: Record<string, number> }>('/policy'),
  tickets: async (params: { search?: string; priority?: string; status?: string; reviewRequired?: boolean } = {}, signal?: AbortSignal) => {
    const query = new URLSearchParams()
    if (params.search) query.set('search', params.search)
    if (params.priority && params.priority !== 'All') query.set('priority', params.priority)
    if (params.status && params.status !== 'All') query.set('status', params.status)
    if (params.reviewRequired !== undefined) query.set('review_required', String(params.reviewRequired))
    const pageSize = 250
    query.set('limit', String(pageSize))
    const tickets: Ticket[] = []
    while (true) {
      query.set('offset', String(tickets.length))
      const page = await getJson<Ticket[]>(`/tickets?${query}`, { signal })
      tickets.push(...page)
      if (page.length < pageSize) return tickets
    }
  },
  createTicket: (payload: NewTicket) =>
    getJson<Ticket>('/tickets', { method: 'POST', body: JSON.stringify(payload) }),
  reviewTicket: (ticketId: string, payload: { action: 'approve' | 'override'; priority?: string; department?: string; note?: string }) =>
    getJson<Ticket>(`/tickets/${ticketId}/review`, { method: 'POST', body: JSON.stringify(payload) }),
  updateStatus: (ticketId: string, payload: { status: string; reason?: string }) =>
    getJson<Ticket>(`/tickets/${ticketId}/status`, { method: 'PATCH', body: JSON.stringify(payload) }),
  assignTicket: (ticketId: string, agentId: number) =>
    getJson<Ticket>(`/tickets/${ticketId}/assignment`, { method: 'POST', body: JSON.stringify({ agent_id: agentId }) }),
  ticketHistory: (ticketId: string) => getJson<Array<{ id: number; from_status: string | null; to_status: string; actor: string; reason: string | null; created_at: string }>>(`/tickets/${ticketId}/history`),
  auditLogs: () => getJson<AuditLog[]>('/audit-logs'),
  knowledgeBase: () => getJson<KnowledgeBaseDocument[]>('/knowledge-base'),
  createDepartment: (name: string) => getJson('/departments', { method: 'POST', body: JSON.stringify({ name }) }),
  changeSla: (priority: string, hours: number) => getJson('/policy/sla/' + encodeURIComponent(priority), {
    method: 'PUT', body: JSON.stringify({ response_target_hours: hours }),
  }),
  departments: () => getJson<Array<{ id: number; name: string }>>('/departments'),
  agents: () => getJson<Array<{ id: number; name: string; email: string; department: string; is_available: boolean }>>('/agents'),
  createResponseDraft: (ticketId: string) => getJson<ResponseDraft>(`/tickets/${ticketId}/response-draft`, { method: 'POST' }),
  responseDrafts: (ticketId: string) => getJson<ResponseDraft[]>(`/tickets/${ticketId}/response-drafts`),
  comments: (ticketId: string) => getJson<TicketComment[]>(`/tickets/${ticketId}/comments`),
  addComment: (ticketId: string, body: string, visibility: TicketComment["visibility"]) =>
    getJson<TicketComment>(`/tickets/${ticketId}/comments`, { method: "POST", body: JSON.stringify({ body, visibility }) }),
  feedback: (ticketId: string) => getJson<Feedback | null>(`/tickets/${ticketId}/feedback`),
  submitFeedback: (ticketId: string, rating: number, comment: string | null) =>
    getJson<Feedback>(`/tickets/${ticketId}/feedback`, { method: "POST", body: JSON.stringify({ rating, comment }) }),
  sendResponseDraft: (id: number) => getJson<ResponseDraft>(`/response-drafts/${id}/send`, { method: "POST" }),
  approveResponseDraft: (draftId: number) => getJson<ResponseDraft>(`/response-drafts/${draftId}/approve`, { method: 'POST' }),
}

export const fallbackDashboard: Dashboard = {
  total_tickets: 0,
  open_tickets: 0,
  resolved_tickets: 0,
  critical_tickets: 0,
  average_first_response_minutes: null,
  average_resolution_hours: null,
  sla_compliance_rate: null,
  sla_breach_rate: null,
  ai_automation_coverage: 0,
  human_override_rate: 0,
  verified_label_count: 0,
  classification_accuracy: null,
  classification_accuracy_note: 'No live data is available; start the API to load PostgreSQL metrics.',
  volume_by_day: [],
  department_load: [],
  sentiment_trend: [],
}
