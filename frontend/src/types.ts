export type Priority = 'Critical' | 'High' | 'Medium' | 'Low'
export type TicketStatus =
  | 'New'
  | 'AI Triaged'
  | 'Human Review'
  | 'Assigned'
  | 'In Progress'
  | 'Pending Customer'
  | 'Resolved'
  | 'Closed'
  | 'Reopened'
  | 'Escalated'

export interface Ticket {
  id: string
  subject: string
  description: string
  customer_name: string
  customer_email: string
  channel: 'Email' | 'Web' | 'Chat' | 'API'
  category: string
  priority: Priority
  sentiment: 'Positive' | 'Neutral' | 'Negative'
  department: string
  status: TicketStatus
  confidence: number
  review_required: boolean
  ai_source: string
  assigned_agent: string | null
  assigned_agent_id: number | null
  allowed_statuses: TicketStatus[]
  recommended_department: string | null
  recommended_priority?: Priority | null
  priority_confirmation_required?: boolean
  priority_review_due_at?: string | null
  sla_due_at: string
  created_at: string
  first_response_at: string | null
  resolved_at: string | null
  sla_target_hours: number
  sla_breached: boolean
  last_activity: string
}

export interface Dashboard {
  total_tickets: number
  open_tickets: number
  resolved_tickets: number
  critical_tickets: number
  average_first_response_minutes: number | null
  average_resolution_hours: number | null
  sla_compliance_rate: number | null
  sla_breach_rate: number | null
  ai_automation_coverage: number
  human_override_rate: number
  verified_label_count: number
  classification_accuracy: number | null
  classification_accuracy_note: string
  volume_by_day: Array<{ day: string; tickets: number }>
  department_load: Array<{ department: string; tickets: number }>
  sentiment_trend: Array<{ sentiment: string; tickets: number }>
}

export interface AuditLog {
  id: string
  ticket_id: string | null
  action: string
  actor: string
  details: string
  created_at: string
}

export interface KnowledgeBaseDocument {
  id: string
  title: string
  category: string
  summary: string
  source: string
  updated_at: string
}

export interface ResponseDraft {
  id: number
  ticket_id: string
  provider: string
  model_version: string
  body: string
  source_document_ids: string[]
  approval_status: string
  created_at: string
  approved_at: string | null
}

export interface TicketComment {
  id: number
  body: string
  visibility: 'public' | 'internal'
  author: string
  created_at: string
}

export interface Feedback {
  rating: number
  comment: string | null
  created_at: string
}

export interface NewTicket {
  subject: string
  description: string
  customer_name: string
  customer_email: string
  channel: 'Email' | 'Web' | 'Chat' | 'API'
}
