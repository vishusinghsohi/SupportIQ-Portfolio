import { lazy, Suspense, useEffect, useMemo, useState, type FormEvent, type ReactNode } from 'react'
import {
  Activity,
  AlertCircle,
  AlertTriangle,
  ArrowUpRight,
  BarChart3,
  BookOpenText,
  BrainCircuit,
  Building2,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  CircleDot,
  Clock,
  Download,
  FileText,
  Filter,
  Gauge,
  Inbox,
  LayoutDashboard,
  Menu,
  MessageSquareText,
  Plus,
  RefreshCw,
  Search,
  Send,
  Settings2,
  ShieldCheck,
  SlidersHorizontal,
  Sparkles,
  Ticket as TicketIcon,
  TrendingUp,
  Users,
  X,
  Zap,
  type LucideIcon,
} from 'lucide-react'
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'

import { ApiError, api, clearAuthToken, fallbackDashboard, type Identity } from './api'
import { portfolioMode } from './ProductSite'
import { useAuthOptions } from './authOptions'
import type { Dashboard, KnowledgeBaseDocument, NewTicket, Ticket, TicketStatus } from './types'
import { TicketConversation } from './TicketConversation'
import { OperationsPage } from './OperationsPage'
import { WorkspaceAdmin } from './WorkspaceAdmin'
import { ReviewControls, type ReviewChanges } from './ReviewControls'
import { calculateRoi, type RoiInputs } from './utils/roi'

type PageName =
  | 'Overview'
  | 'Ticket Inbox'
  | 'Create Ticket'
  | 'Customer Portal'
  | 'AI Triage'
  | 'Departments'
  | 'Agents'
  | 'SLA Monitoring'
  | 'Knowledge Base'
  | 'AI Response Assistant'
  | 'Analytics'
  | 'AI Performance'
  | 'Business Impact'
  | 'Audit Logs'
  | 'Settings'

interface NavigationItem {
  label: PageName
  icon: LucideIcon
  section: 'Workspace' | 'Operations' | 'Insights' | 'Admin'
}

const navigation: NavigationItem[] = [
  { label: 'Overview', icon: LayoutDashboard, section: 'Workspace' },
  { label: 'Ticket Inbox', icon: Inbox, section: 'Workspace' },
  { label: 'Create Ticket', icon: Plus, section: 'Workspace' },
  { label: 'Customer Portal', icon: TicketIcon, section: 'Workspace' },
  { label: 'AI Triage', icon: BrainCircuit, section: 'Operations' },
  { label: 'Departments', icon: Building2, section: 'Operations' },
  { label: 'Agents', icon: Users, section: 'Operations' },
  { label: 'SLA Monitoring', icon: Clock, section: 'Operations' },
  { label: 'Knowledge Base', icon: BookOpenText, section: 'Operations' },
  { label: 'AI Response Assistant', icon: MessageSquareText, section: 'Operations' },
  { label: 'Analytics', icon: BarChart3, section: 'Insights' },
  { label: 'AI Performance', icon: Activity, section: 'Insights' },
  { label: 'Business Impact', icon: TrendingUp, section: 'Insights' },
  { label: 'Audit Logs', icon: FileText, section: 'Admin' },
  { label: 'Settings', icon: Settings2, section: 'Admin' },
]

const ResponseAssistantPage = lazy(async () => ({ default: (await import('./ResponseAssistant')).ResponseAssistantPage }))
const staffRoles = ['support_agent', 'support_manager', 'administrator']
const chartColors = ['#19b7a4', '#6684f2', '#f3b562', '#e36b84', '#a58be7']
const demoWorkspaceName = 'Northstar SaaS (demo)'

function formatToday(): string {
  return new Intl.DateTimeFormat('en-CA', {
    weekday: 'long',
    month: 'long',
    day: 'numeric',
    year: 'numeric',
  }).format(new Date())
}

function roleLabel(roles: string[]): string {
  if (roles.includes('administrator')) return 'Administrator'
  if (roles.includes('support_manager')) return 'Support manager'
  if (roles.includes('support_agent')) return 'Support agent'
  if (roles.includes('customer')) return 'Customer'
  return 'Demo user'
}

function downloadCsv(filename: string, rows: Array<Record<string, string | number | boolean | null>>): void {
  if (!rows.length) return
  const columns = Object.keys(rows[0])
  const escape = (value: string | number | boolean | null): string => {
    const raw = value === null ? '' : String(value)
    const text = typeof value === 'string' && /^[\s]*[=+@-]|^[\t\r\n]/.test(raw) ? "'" + raw : raw
    return /[",\n]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text
  }
  const csv = [columns.join(','), ...rows.map((row) => columns.map((column) => escape(row[column])).join(','))].join('\n')
  const blob = new Blob([csv], { type: 'text/csv;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  link.click()
  URL.revokeObjectURL(url)
}

function formatRelativeDate(value: string): string {
  const date = new Date(value)
  const hours = Math.max(0, Math.round((Date.now() - date.getTime()) / 3_600_000))
  if (hours < 1) return 'Just now'
  if (hours < 24) return `${hours}h ago`
  return `${Math.round(hours / 24)}d ago`
}

function formatPercent(value: number | null): string {
  return value === null ? '—' : `${value}%`
}

function initials(name: string): string {
  return name
    .split(' ')
    .map((part) => part[0])
    .join('')
    .slice(0, 2)
    .toUpperCase()
}

function cx(...values: Array<string | false | null | undefined>): string {
  return values.filter(Boolean).join(' ')
}

function App() {
  const [activePage, setActivePage] = useState<PageName>('Overview')
  const [dashboard, setDashboard] = useState<Dashboard | null>(null)
  const [tickets, setTickets] = useState<Ticket[]>([])
  const [knowledgeBase, setKnowledgeBase] = useState<KnowledgeBaseDocument[]>([])
  const [auditLogs, setAuditLogs] = useState<Array<{ id: string; ticket_id: string | null; action: string; actor: string; details: string; created_at: string }>>([])
  const [search, setSearch] = useState('')
  const [priorityFilter, setPriorityFilter] = useState('All')
  const [statusFilter, setStatusFilter] = useState('All')
  const [selectedTicket, setSelectedTicket] = useState<Ticket | null>(null)
  const [mobileNavOpen, setMobileNavOpen] = useState(false)
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [apiError, setApiError] = useState<string | null>(null)
  const [authRequired, setAuthRequired] = useState(false)
  const [currentUser, setCurrentUser] = useState<Identity | null>(null)
  const [switchingView, setSwitchingView] = useState(false)

  const loadData = async (isRefresh = false, rolesOverride?: string[]) => {
    if (isRefresh) setRefreshing(true)
    else setLoading(true)
    try {
      const roles = rolesOverride ?? currentUser?.roles ?? []
      const auditPromise = roles.includes('customer') && !roles.some((role) => staffRoles.includes(role)) ? Promise.resolve([]) : api.auditLogs()
      const [dashboardData, ticketData, kbData, auditData] = await Promise.all([
        api.dashboard(),
        api.tickets(),
        api.knowledgeBase(),
        auditPromise,
      ])
      setDashboard(dashboardData)
      setTickets(ticketData)
      setSelectedTicket((current) => current ? ticketData.find((item) => item.id === current.id) ?? null : null)
      setKnowledgeBase(kbData)
      setAuditLogs(auditData)
      setApiError(null)
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) {
        clearAuthToken()
        setCurrentUser(null)
        setSelectedTicket(null)
        setDashboard(null)
        setTickets([])
        setActivePage('Overview')
        setAuthRequired(true)
        setLoading(false)
        setRefreshing(false)
        return
      }
      setDashboard(fallbackDashboard)
      setTickets([])
      setKnowledgeBase([])
      setAuditLogs([])
      setApiError('Live data is unavailable. Check the API connection and refresh.')
    } finally {
      setLoading(false)
      setRefreshing(false)
    }
  }

  useEffect(() => {
    const bootstrap = async () => {
      try {
        const user = await api.me()
        setCurrentUser(user)
        await loadData(false, user.roles)
      } catch (error) {
        if (error instanceof ApiError && error.status === 401) clearAuthToken()
        setAuthRequired(true)
        setLoading(false)
      }
    }
    void bootstrap()
  }, [])

  const handleLogin = async (email: string, password: string) => {
    const result = await api.login({ email, password })
    setCurrentUser(result.user)
    setAuthRequired(false)
    await loadData(false, result.user.roles)
  }

  const visibleTickets = useMemo(() => {
    const needle = search.trim().toLowerCase()
    return tickets.filter((ticket) => {
      const matchesSearch = !needle || `${ticket.id} ${ticket.subject} ${ticket.customer_name} ${ticket.department}`.toLowerCase().includes(needle)
      const matchesPriority = priorityFilter === 'All' || ticket.priority === priorityFilter
      const matchesStatus = statusFilter === 'All' || ticket.status === statusFilter
      return matchesSearch && matchesPriority && matchesStatus
    })
  }, [tickets, search, priorityFilter, statusFilter])

  const handleReview = async (ticket: Ticket, action: 'approve' | 'override', changes?: ReviewChanges) => {
    try {
      const updated = await api.reviewTicket(ticket.id, {
        action,
        ...changes,
      })
      setTickets((current) => current.map((item) => (item.id === updated.id ? updated : item)))
      setSelectedTicket((current) => current?.id === updated.id ? updated : current)
      void api.dashboard().then(setDashboard).catch(() => undefined)
      setApiError(null)
    } catch (error) {
      throw error
    }
  }

  const handleCreateTicket = async (payload: NewTicket) => {
    const created = await api.createTicket(payload)
    setTickets((current) => [created, ...current])
    void api.dashboard().then(setDashboard).catch(() => undefined)
    setActivePage(isCustomer ? 'Customer Portal' : 'Ticket Inbox')
    setSelectedTicket(created)
    setApiError(null)
  }

  const handleStatusUpdate = async (ticketId: string, status: TicketStatus) => {
    try {
      const updated = await api.updateStatus(ticketId, { status, reason: `Updated from the ticket detail view.` })
      setTickets((current) => current.map((item) => item.id === updated.id ? updated : item))
      setSelectedTicket(updated)
      void api.dashboard().then(setDashboard).catch(() => undefined)
      setApiError(null)
    } catch {
      setApiError('The status change was rejected by the workflow rules or could not be saved.')
    }
  }

  const handleAssignment = async (ticketId: string, agentId: number) => {
    try {
      const updated = await api.assignTicket(ticketId, agentId)
      setTickets((current) => current.map((item) => item.id === updated.id ? updated : item))
      setSelectedTicket(updated)
      void api.dashboard().then(setDashboard).catch(() => undefined)
      setApiError(null)
    } catch {
      setApiError('The assignment could not be saved. Confirm the agent and review permissions.')
    }
  }

  const pageTitle = activePage === 'Overview' ? 'Support overview' : activePage
  const reviewCount = tickets.filter((ticket) => ticket.review_required).length
  const displayName = currentUser?.full_name ?? 'Demo workspace user'
  const displayInitials = initials(displayName)
  const isCustomer = Boolean(currentUser?.roles.includes('customer') && !currentUser.roles.some((role) => ['support_agent', 'support_manager', 'administrator'].includes(role)))
  const switchView = async () => {
    setSwitchingView(true)
    try {
      const user = await api.switchPortfolioView(isCustomer ? 'agent' : 'customer')
      setCurrentUser(user)
      setSelectedTicket(null)
      setDashboard(null)
      setTickets([])
      setAuditLogs([])
      setKnowledgeBase([])
      setActivePage(user.roles.includes('customer') ? 'Customer Portal' : 'Ticket Inbox')
      await loadData(false, user.roles)
    } catch {
      setApiError('Could not switch views. Refresh your workspace and try again.')
    } finally {
      setSwitchingView(false)
    }
  }
  const workspaceName = currentUser?.organization_id === 1 ? demoWorkspaceName : (currentUser?.organization_name ?? 'SupportIQ')
  const logout = async () => {
    try {
      await api.logout()
    } catch (error) {
      if (!(error instanceof ApiError && error.status === 401)) {
        setApiError('Sign out failed. Check your connection and retry.')
        return
      }
    }
    clearAuthToken()
    setCurrentUser(null)
    setSelectedTicket(null)
    setTickets([])
    setDashboard(null)
    setApiError(null)
    setActivePage('Overview')
    setAuthRequired(true)
  }

  const visibleNavigation = navigation.filter((item) => isCustomer
    ? (['Overview', 'Customer Portal', 'Create Ticket', 'Knowledge Base'].includes(item.label) ||
      (item.label === 'Settings' && currentUser?.organization_id !== 1))
    : item.label !== 'Customer Portal')

  if (authRequired) return <LoginPage onLogin={handleLogin} />

  return (
    <div className="app-shell">
      <aside className={cx('sidebar', mobileNavOpen && 'sidebar-open')}>
        <div className="brand-lockup">
          <div className="brand-mark"><Zap size={18} strokeWidth={2.5} /></div>
          <div>
            <div className="brand-name">Support<span>IQ</span></div>
            <div className="brand-caption">Service intelligence</div>
          </div>
          <button className="icon-button sidebar-close" onClick={() => setMobileNavOpen(false)} aria-label="Close navigation">
            <X size={18} />
          </button>
        </div>

        <div className="workspace-switcher">
          <div className="workspace-avatar">N</div>
          <div className="workspace-copy">
            <div className="eyebrow">{currentUser?.organization_id === 1 ? "Demo workspace" : "Workspace"}</div>
            <strong>{workspaceName}</strong>
          </div>
          <ChevronDown size={15} className="muted-icon" />
        </div>

        <nav className="sidebar-nav" aria-label="Main navigation">
          {(['Workspace', 'Operations', 'Insights', 'Admin'] as const).map((section) => (
            <div className="nav-section" key={section}>
              <div className="nav-section-label">{section}</div>
              {visibleNavigation.filter((item) => item.section === section).map((item) => {
                const Icon = item.icon
                return (
                  <button
                    type="button"
                    key={item.label}
                    aria-label={item.label}
                    className={cx('nav-item', activePage === item.label && 'active')}
                    onClick={() => {
                      setActivePage(item.label)
                      setMobileNavOpen(false)
                    }}
                  >
                    <Icon size={17} strokeWidth={activePage === item.label ? 2.3 : 1.8} />
                    <span>{item.label}</span>
                    {item.label === 'AI Triage' && reviewCount > 0 && <span className="nav-count">{reviewCount}</span>}
                  </button>
                )
              })}
            </div>
          ))}
        </nav>

        <div className="sidebar-footer">
          <div className="ai-status-card">
            <div className="ai-status-icon"><ShieldCheck size={16} /></div>
            <div>
              <strong>Guardrails active</strong>
              <span>Human review enforced</span>
            </div>
            <CircleDot size={10} className="status-dot" />
          </div>
          <div className="user-card">
            <div className="user-avatar">{displayInitials}</div>
            <div className="user-copy">
              <strong>{displayName}</strong>
              <span>{roleLabel(currentUser?.roles ?? [])}</span>
            </div>
          </div>
        </div>
      </aside>

      <div className="main-shell">
        <header className="topbar">
          <div className="topbar-left">
            <button className="icon-button mobile-menu" onClick={() => setMobileNavOpen(true)} aria-label="Open navigation">
              <Menu size={20} />
            </button>
            <div className="breadcrumb"><span>{workspaceName}</span><ChevronRight size={14} /><strong>{activePage}</strong></div>
          </div>
          <div className="topbar-actions">
            {currentUser?.portfolio_workspace && <button className="button secondary" type="button" disabled={switchingView || loading || refreshing}
              onClick={() => void switchView()}>{isCustomer ? 'Switch to agent view' : 'Switch to customer view'}</button>}
            {currentUser && <button className="button secondary" type="button" onClick={() => void logout()}>Sign out</button>}
          </div>
        </header>

        <main className="page-content">
          <div className="page-heading">
            <div>
              <div className="section-kicker">{formatToday()} <span className={cx('live-chip', apiError && 'snapshot-chip')}><span /> {apiError ? 'Offline' : 'Live data'}</span></div>
              <h1>{pageTitle}</h1>
              <p>{activePage === 'Overview' ? 'Here is what is happening across your support operation today.' : pageDescription(activePage)}</p>
            </div>
            <div className="heading-actions">
              <button type="button" className="button secondary" onClick={() => void loadData(true)} disabled={refreshing}><RefreshCw size={15} className={refreshing ? 'spin' : ''} /> Refresh</button>
              <button type="button" className="button primary" onClick={() => setActivePage('Create Ticket')}><Plus size={16} /> New ticket</button>
            </div>
          </div>

          {apiError && <div className="notice warning"><AlertCircle size={17} /><span>{apiError}</span><button onClick={() => setApiError(null)} aria-label="Dismiss"><X size={15} /></button></div>}

          {loading && !dashboard ? <LoadingState /> : (
            <>
              {activePage === 'Overview' && dashboard && <OverviewPage dashboard={dashboard} tickets={visibleTickets} onSelect={setSelectedTicket} onNavigate={setActivePage} />}
              {activePage === 'Ticket Inbox' && <TicketInbox tickets={visibleTickets} search={search} setSearch={setSearch} priorityFilter={priorityFilter} setPriorityFilter={setPriorityFilter} statusFilter={statusFilter} setStatusFilter={setStatusFilter} onSelect={setSelectedTicket} />}
              {activePage === 'Create Ticket' && <CreateTicketPage key={currentUser?.id} onCreate={handleCreateTicket} identity={isCustomer || currentUser?.portfolio_workspace ? currentUser : null} />}
              {activePage === 'Customer Portal' && <CustomerPortalPage tickets={visibleTickets} onSelect={setSelectedTicket} />}
              {activePage === 'AI Triage' && <AITriagePage key={currentUser?.organization_id} tickets={tickets.filter((ticket) => ticket.review_required)} selectedTicket={selectedTicket} onSelect={setSelectedTicket} onReview={handleReview} />}
              {activePage === 'SLA Monitoring' && dashboard && <SLAMonitoring dashboard={dashboard} tickets={tickets} onSelect={setSelectedTicket} />}
              {activePage === 'Analytics' && dashboard && <AnalyticsPage dashboard={dashboard} />}
              {activePage === 'Knowledge Base' && <KnowledgeBasePage documents={knowledgeBase} />}
              {activePage === 'AI Response Assistant' && <Suspense fallback={<LoadingState />}><ResponseAssistantPage tickets={tickets} onPublished={() => void loadData(true)} /></Suspense>}
              {activePage === 'Audit Logs' && <AuditLogsPage logs={auditLogs} />}
              {activePage === 'Business Impact' && <BusinessImpactPage dashboard={dashboard} />}
              {!isCustomer && ['Departments', 'Agents', 'AI Performance', 'Settings'].includes(activePage) && <OperationsPage page={activePage} dashboard={dashboard} tickets={tickets} />}
              {activePage === 'Settings' && currentUser && currentUser.organization_id !== 1 &&
                <WorkspaceAdmin user={currentUser} onKnowledge={() => void loadData(true)} />}
            </>
          )}
        </main>
      </div>

      {selectedTicket && activePage !== 'AI Triage' && <TicketDrawer key={selectedTicket.id} ticket={selectedTicket} canOperate={Boolean(currentUser?.roles.some((role) => ['support_agent', 'support_manager', 'administrator'].includes(role)))} onClose={() => setSelectedTicket(null)} onReview={handleReview} onStatusUpdate={handleStatusUpdate} onAssign={handleAssignment} onReply={() => { void api.tickets().then((fresh) => { setTickets(fresh); setSelectedTicket((current) => current ? fresh.find((item) => item.id === current.id) ?? null : null) }).catch(() => setApiError('Refresh to see updated ticket recommendations.')); void api.dashboard().then(setDashboard).catch(() => undefined) }} />}
    </div>
  )
}

function LoginPage({ onLogin }: { onLogin: (email: string, password: string) => Promise<void> }) {
  const options = useAuthOptions()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    setSubmitting(true)
    setError(null)
    try {
      await onLogin(email, password)
    } catch (error) {
      setError(error instanceof ApiError && error.status === 401 ? 'The email address or password is incorrect.'
        : error instanceof ApiError && error.status === 429 ? 'Too many attempts. Wait a minute and try again.'
        : 'Sign-in is temporarily unavailable. Try again in a moment.')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="login-shell">
      <form className="panel login-card" onSubmit={submit}>
        <div className="brand-lockup login-brand">
          <div className="brand-mark"><Zap size={18} strokeWidth={2.5} /></div>
          <div><div className="brand-name">Support<span>IQ</span></div><div className="brand-caption">Service intelligence</div></div>
        </div>
        <div className="panel-kicker">Secure workspace access</div>
        <h1>Sign in to SupportIQ</h1>
        <p className="panel-subtitle">Sign in with your workspace account.</p>
        {error && <div className="notice error" role="alert"><AlertCircle size={16} />{error}</div>}
        <label><span>Email</span><input type="email" autoComplete="username" required value={email} onChange={(event) => setEmail(event.target.value)} /></label>
        <label><span>Password</span><input type="password" autoComplete="current-password" required minLength={8} value={password} onChange={(event) => setPassword(event.target.value)} /></label>
        <button className="button primary login-submit" type="submit" disabled={submitting}>{submitting ? 'Signing in...' : 'Sign in'}</button>
        <div className="login-links">
          {options?.password_recovery && <a href="/account?step=reset">Forgot your password?</a>}
          {options?.registration ? <a href="/account?step=start">Create an account</a> : portfolioMode && <a href="/contact">Reviewer access</a>}
        </div>
      </form>
    </div>
  )
}

function pageDescription(page: PageName): string {
  const descriptions: Record<PageName, string> = {
    Overview: 'Here is what is happening across your support operation today.',
    'Ticket Inbox': 'Search, filter and route the work that needs attention.',
    'Create Ticket': 'Capture a customer request and send it through AI-assisted triage.',
    'Customer Portal': 'Submit requests and follow the status of your support tickets.',
    'AI Triage': 'Review predictions that need a human decision before routing.',
    Departments: 'Understand queue ownership and workload by department.',
    Agents: 'Monitor assignment load and operational capacity.',
    'SLA Monitoring': 'Track response commitments and surface risk before breach.',
    'Knowledge Base': 'Manage the source material used to ground suggested responses.',
    'AI Response Assistant': 'Create source-attributed drafts that an agent must approve.',
    Analytics: 'Explore operational trends and service performance.',
    'AI Performance': 'Review model coverage, confidence and human intervention.',
    'Business Impact': 'Connect operational improvements to measurable business value.',
    'Audit Logs': 'Trace predictions, decisions and important ticket events.',
    Settings: 'Configure policies, integrations and workspace controls.',
  }
  return descriptions[page]
}

function LoadingState() {
  return <div className="loading-state"><div className="loading-orb"><RefreshCw size={20} className="spin" /></div><strong>Loading workspace data</strong><span>Connecting to the SupportIQ service...</span></div>
}

interface MetricCardProps {
  label: string
  value: string
  meta: string
  icon: LucideIcon
  tone?: 'teal' | 'blue' | 'amber' | 'rose'
  onClick?: () => void
}

function MetricCard({ label, value, meta, icon: Icon, tone = 'teal', onClick }: MetricCardProps) {
  return <button type="button" className={cx('metric-card', `metric-${tone}`)} onClick={onClick}>
    <div className="metric-top"><span>{label}</span><span className="metric-icon"><Icon size={17} /></span></div>
    <div className="metric-value">{value}</div>
    <div className="metric-meta">{meta}</div>
  </button>
}

function OverviewPage({ dashboard, tickets, onSelect, onNavigate }: { dashboard: Dashboard; tickets: Ticket[]; onSelect: (ticket: Ticket) => void; onNavigate: (page: PageName) => void }) {
  return <div className="content-stack">
    <section className="metric-grid">
      <MetricCard label="Open tickets" value={dashboard.open_tickets.toLocaleString()} meta={`${dashboard.critical_tickets} critical need attention`} icon={Inbox} tone="teal" onClick={() => onNavigate('Ticket Inbox')} />
      <MetricCard label="SLA compliance" value={formatPercent(dashboard.sla_compliance_rate)} meta={`${formatPercent(dashboard.sla_breach_rate)} breach rate`} icon={Gauge} tone="blue" onClick={() => onNavigate('SLA Monitoring')} />
      <MetricCard label="Avg. first response" value={dashboard.average_first_response_minutes ? `${dashboard.average_first_response_minutes}m` : '—'} meta="From tracked response events" icon={Clock} tone="amber" onClick={() => onNavigate('SLA Monitoring')} />
      <MetricCard label="AI automation" value={`${dashboard.ai_automation_coverage}%`} meta={`${dashboard.human_override_rate}% human override rate`} icon={Sparkles} tone="rose" onClick={() => onNavigate('AI Performance')} />
    </section>

    <section className="dashboard-grid">
      <div className="panel chart-panel">
        <div className="panel-header"><div><div className="panel-kicker">Volume trend</div><h2>Ticket volume</h2></div></div>
        <div className="chart-legend"><span><i className="legend-dot teal-dot" /> Incoming tickets</span><span className="legend-muted">Last 7 days</span></div>
        <div className="area-chart"><ResponsiveContainer width="100%" height="100%"><AreaChart data={dashboard.volume_by_day} margin={{ top: 10, right: 6, left: -22, bottom: 0 }}><defs><linearGradient id="volumeGradient" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#19b7a4" stopOpacity={0.33} /><stop offset="100%" stopColor="#19b7a4" stopOpacity={0.02} /></linearGradient></defs><CartesianGrid vertical={false} stroke="#e7edf5" /><XAxis dataKey="day" tickLine={false} axisLine={false} tick={{ fill: '#8996aa', fontSize: 11 }} /><YAxis tickLine={false} axisLine={false} tick={{ fill: '#8996aa', fontSize: 11 }} allowDecimals={false} /><Tooltip content={<ChartTooltip />} /><Area type="monotone" dataKey="tickets" stroke="#19b7a4" strokeWidth={2.5} fill="url(#volumeGradient)" /></AreaChart></ResponsiveContainer></div>
      </div>
      <div className="panel sla-panel">
        <div className="panel-header"><div><div className="panel-kicker">Service health</div><h2>SLA performance</h2></div><button className="text-link" onClick={() => onNavigate('SLA Monitoring')}>View details <ArrowUpRight size={14} /></button></div>
        <div className="sla-score"><div className="score-ring" style={{ '--score': `${dashboard.sla_compliance_rate ?? 0}%` } as React.CSSProperties}><div><strong>{formatPercent(dashboard.sla_compliance_rate)}</strong><span>compliant</span></div></div><div className="score-copy"><div><span className="tiny-dot green" /> Within target <strong>{Math.round((dashboard.sla_compliance_rate ?? 0) / 100 * dashboard.total_tickets)}</strong></div><div><span className="tiny-dot red" /> At risk / breached <strong>{dashboard.critical_tickets}</strong></div></div></div>
        <div className="sla-callout"><AlertTriangle size={16} /><div><strong>Critical attention required</strong><span>Review escalated incidents before the next response window.</span></div><ChevronRight size={16} /></div>
      </div>
    </section>

    <section className="dashboard-grid lower-grid">
      <div className="panel table-panel"><div className="panel-header"><div><div className="panel-kicker">Needs attention</div><h2>Recent tickets</h2></div><button className="text-link" onClick={() => onNavigate('Ticket Inbox')}>View inbox <ArrowUpRight size={14} /></button></div><TicketTable tickets={tickets.slice(0, 5)} onSelect={onSelect} /></div>
      <div className="panel department-panel"><div className="panel-header"><div><div className="panel-kicker">Workload split</div><h2>By department</h2></div></div><div className="department-chart"><ResponsiveContainer width="100%" height="100%"><BarChart data={dashboard.department_load.slice(0, 5)} layout="vertical" margin={{ top: 0, right: 8, left: 0, bottom: 0 }}><CartesianGrid horizontal={false} stroke="#eef2f7" /><XAxis type="number" hide /><YAxis type="category" dataKey="department" width={118} tickLine={false} axisLine={false} tick={{ fill: '#64748b', fontSize: 11 }} /><Tooltip content={<ChartTooltip />} /><Bar dataKey="tickets" radius={[0, 5, 5, 0]} barSize={12}>{dashboard.department_load.slice(0, 5).map((item, index) => <Cell key={item.department} fill={chartColors[index % chartColors.length]} />)}</Bar></BarChart></ResponsiveContainer></div></div>
    </section>

    <section className="insight-strip"><div className="insight-icon"><TrendingUp size={18} /></div><div><strong>Operational signal</strong><span>Average response time is measured from tracked events. Connect verified labels to unlock classification accuracy.</span></div><button onClick={() => onNavigate('Business Impact')}>Explore business impact <ArrowUpRight size={14} /></button></section>
  </div>
}

function ChartTooltip({ active, payload, label }: { active?: boolean; payload?: Array<{ value?: number | string; name?: string }>; label?: string }) {
  if (!active || !payload?.length) return null
  return <div className="chart-tooltip"><span>{label}</span><strong>{payload[0].value} tickets</strong></div>
}

function TicketInbox({ tickets, search, setSearch, priorityFilter, setPriorityFilter, statusFilter, setStatusFilter, onSelect }: { tickets: Ticket[]; search: string; setSearch: (value: string) => void; priorityFilter: string; setPriorityFilter: (value: string) => void; statusFilter: string; setStatusFilter: (value: string) => void; onSelect: (ticket: Ticket) => void }) {
  return <div className="content-stack"><div className="panel inbox-toolbar"><div className="filter-search"><Search size={16} /><input placeholder="Search ID, subject or customer" value={search} onChange={(event) => setSearch(event.target.value)} /></div><div className="filter-actions"><label><Filter size={15} /> Priority <select value={priorityFilter} onChange={(event) => setPriorityFilter(event.target.value)}><option>All</option><option>Critical</option><option>High</option><option>Medium</option><option>Low</option></select></label><label><SlidersHorizontal size={15} /> Status <select value={statusFilter} onChange={(event) => setStatusFilter(event.target.value)}><option>All</option><option>New</option><option>AI Triaged</option><option>Human Review</option><option>Assigned</option><option>In Progress</option><option>Pending Customer</option><option>Escalated</option><option>Reopened</option><option>Resolved</option><option>Closed</option></select></label><button className="button secondary" type="button" onClick={() => downloadCsv('supportiq-tickets.csv', tickets.map((ticket) => ({ id: ticket.id, subject: ticket.subject, customer: ticket.customer_name, priority: ticket.priority, department: ticket.department, status: ticket.status, created_at: ticket.created_at })))} disabled={!tickets.length}><Download size={15} /> Export</button></div></div><div className="panel table-panel full-panel"><div className="table-summary"><span><strong>{tickets.length}</strong> tickets matching view</span><span className="table-summary-right"><span className="status-key"><i className="tiny-dot red" /> Needs attention</span><span className="status-key"><i className="tiny-dot green" /> On track</span></span></div><TicketTable tickets={tickets} onSelect={onSelect} emptyMessage="No tickets match the current filters." /></div></div>
}

function CustomerPortalPage({ tickets, onSelect }: { tickets: Ticket[]; onSelect: (ticket: Ticket) => void }) {
  return <div className="content-stack"><div className="panel response-assistant-hero"><div className="information-icon"><TicketIcon size={23} /></div><div><div className="panel-kicker">Customer workspace</div><h2>My support requests</h2><p>Submit a request, track its current status and review the latest activity. Support users manage workflow decisions from the operations console.</p></div></div><div className="panel table-panel full-panel"><div className="table-summary"><span><strong>{tickets.length}</strong> requests visible to this account</span><span className="status-key"><i className="tiny-dot green" /> Access is customer-scoped</span></div><TicketTable tickets={tickets} onSelect={onSelect} emptyMessage="No support requests yet." /></div><div className="notice info"><ShieldCheck size={17} /><span>Customer access is enforced by the API. Other customers' tickets, audit logs and support-user actions are not available in this view.</span></div></div>
}

function TicketTable({ tickets, onSelect, emptyMessage = 'No tickets yet.' }: { tickets: Ticket[]; onSelect: (ticket: Ticket) => void; emptyMessage?: string }) {
  if (!tickets.length) return <div className="empty-state"><Inbox size={22} /><strong>{emptyMessage}</strong><span>Try changing the filters or create a new ticket.</span></div>
  return <div className="table-wrap"><table><thead><tr><th>Ticket</th><th>Customer</th><th>Priority</th><th>Department</th><th>Status</th><th>Updated</th><th /></tr></thead><tbody>{tickets.map((ticket) => <tr key={ticket.id} onClick={() => onSelect(ticket)}><td><div className="ticket-cell"><span className="ticket-id">{ticket.id}</span><strong>{ticket.subject}</strong></div></td><td><div className="customer-cell"><span className="customer-avatar">{initials(ticket.customer_name)}</span><span>{ticket.customer_name}</span></div></td><td><PriorityPill priority={ticket.priority} provisional={ticket.priority_confirmation_required} /></td><td><span className="department-text">{ticket.department}</span></td><td><StatusPill status={ticket.status} /></td><td><span className="relative-time">{formatRelativeDate(ticket.created_at)}</span></td><td><ChevronRight size={16} className="row-arrow" /></td></tr>)}</tbody></table></div>
}

function PriorityPill({ priority, provisional = false }: { priority: Ticket['priority']; provisional?: boolean }) {
  return <span className={cx('pill', `priority-${priority.toLowerCase()}`)}><span />{priority}{provisional ? ' · provisional' : ''}</span>
}

function StatusPill({ status }: { status: Ticket['status'] }) {
  const label = status === 'Human Review' ? 'Review' : status
  return <span className={cx('pill', `status-${status.toLowerCase().replaceAll(' ', '-')}`)}>{label}</span>
}

function CreateTicketPage({ onCreate, identity }: { onCreate: (payload: NewTicket) => Promise<void>; identity: Pick<Identity, 'email' | 'full_name' | 'customer_email'> | null }) {
  const [draft, setDraft] = useState<NewTicket>({ subject: '', description: '', customer_name: identity?.full_name ?? '', customer_email: identity?.customer_email ?? identity?.email ?? '', channel: 'Web' })
  const [submitting, setSubmitting] = useState(false)
  const [message, setMessage] = useState<string | null>(null)
  const update = (field: keyof NewTicket, value: string) => setDraft((current) => ({ ...current, [field]: value }))
  const submit = async (event: FormEvent) => {
    event.preventDefault()
    setSubmitting(true)
    setMessage(null)
    try {
      await onCreate(draft)
    } catch {
      setMessage('The ticket could not be submitted. Confirm that the API is running and try again.')
    } finally {
      setSubmitting(false)
    }
  }
  return <div className="create-layout"><form className="panel create-form" onSubmit={submit}><div className="panel-header"><div><div className="panel-kicker">Customer intake</div><h2>New support ticket</h2><p className="panel-subtitle">A ticket ID and AI triage recommendation will be created after submission.</p></div><div className="form-icon"><MessageSquareText size={20} /></div></div>{message && <div className="notice error"><AlertCircle size={16} />{message}</div>}<div className="form-grid"><label><span>Customer name</span><input required value={draft.customer_name} onChange={(event) => update('customer_name', event.target.value)} placeholder="e.g. Harbour Health" /></label><label><span>Customer email</span><input required type="email" readOnly={Boolean(identity)} value={draft.customer_email} onChange={(event) => update('customer_email', event.target.value)} placeholder="name@company.com" /></label></div><label><span>Subject</span><input required minLength={5} value={draft.subject} onChange={(event) => update('subject', event.target.value)} placeholder="Briefly describe the issue" /></label><label><span>Description</span><textarea required minLength={10} value={draft.description} onChange={(event) => update('description', event.target.value)} placeholder="Include the context an agent needs to help..." rows={7} /></label><label><span>Contact channel</span><select value={draft.channel} onChange={(event) => update('channel', event.target.value)}><option>Web</option><option>Email</option><option>Chat</option><option>API</option></select></label><div className="form-footer"><span className="privacy-note"><ShieldCheck size={15} /> Customer text is handled as untrusted input.</span><button className="button primary" type="submit" disabled={submitting}>{submitting ? <RefreshCw size={15} className="spin" /> : <Send size={15} />} {submitting ? 'Submitting...' : 'Submit ticket'}</button></div></form><div className="side-stack"><div className="panel guidance-card"><div className="guidance-icon"><Sparkles size={18} /></div><h3>What happens next?</h3><p>SupportIQ predicts a category, urgency, sentiment and department using the configured triage policy.</p><div className="guidance-step"><span>01</span><div><strong>AI triage</strong><small>Recommendation and confidence are recorded.</small></div></div><div className="guidance-step"><span>02</span><div><strong>Review gate</strong><small>Low-confidence and high-risk work is held for an agent.</small></div></div><div className="guidance-step"><span>03</span><div><strong>Route & monitor</strong><small>Department assignment and SLA tracking begin.</small></div></div></div><div className="panel mini-policy"><ShieldCheck size={17} /><div><strong>Human-in-the-loop policy</strong><span>Generated responses are drafts only. Nothing is sent automatically.</span></div></div></div></div>
}

function priorityReviewOverdue(ticket: Ticket, now: number): boolean {
  return Boolean(ticket.priority_review_due_at && new Date(ticket.priority_review_due_at).getTime() <= now)
}

function AITriagePage({ tickets, selectedTicket, onSelect, onReview }: { tickets: Ticket[]; selectedTicket: Ticket | null; onSelect: (ticket: Ticket) => void; onReview: (ticket: Ticket, action: 'approve' | 'override', changes?: ReviewChanges) => Promise<void> }) {
  const [queue, setQueue] = useState(tickets)
  const [refreshVersion, setRefreshVersion] = useState(0)
  const [refreshFailed, setRefreshFailed] = useState(false)
  const [now, setNow] = useState(Date.now)

  useEffect(() => {
    const controller = new AbortController()
    let refreshing = false
    const refresh = async () => {
      if (refreshing) return
      refreshing = true
      try {
        const pending = await api.tickets({ reviewRequired: true }, controller.signal)
        if (!controller.signal.aborted) {
          setQueue(pending)
          setRefreshFailed(false)
        }
      } catch {
        if (!controller.signal.aborted) setRefreshFailed(true)
      } finally {
        refreshing = false
      }
    }
    void refresh()
    const timer = window.setInterval(() => {
      setNow(Date.now())
      void refresh()
    }, 15_000)
    return () => {
      controller.abort()
      window.clearInterval(timer)
    }
  }, [refreshVersion])

  const ordered = [...queue].sort((left, right) =>
    new Date(left.priority_review_due_at ?? left.sla_due_at).getTime()
    - new Date(right.priority_review_due_at ?? right.sla_due_at).getTime()
  )
  const overdue = ordered.filter((ticket) => priorityReviewOverdue(ticket, now)).length
  const current = ordered.find((ticket) => ticket.id === selectedTicket?.id) ?? ordered[0]

  const complete = async (ticket: Ticket, action: 'approve' | 'override', changes?: ReviewChanges) => {
    await onReview(ticket, action, changes)
    setQueue((pending) => pending.filter((item) => item.id !== ticket.id))
    setRefreshVersion((version) => version + 1)
  }

  return <div className="triage-layout">
    <div className="panel triage-queue">
      <div className="panel-header">
        <div><div className="panel-kicker">Human review queue</div><h2>{ordered.length} decisions waiting</h2></div>
        {overdue > 0 && <span className="queue-badge">{overdue} overdue</span>}
      </div>
      {refreshFailed && <p role="alert">Could not refresh the review queue. Showing the last available list.</p>}
      <div className="queue-list">{ordered.map((ticket) => <button type="button"
        className={cx('queue-item', current?.id === ticket.id && 'selected')} key={ticket.id} onClick={() => onSelect(ticket)}>
        <div className="queue-item-top"><span className="ticket-id">{ticket.id}</span>
          <span className="relative-time">{formatRelativeDate(ticket.created_at)}</span></div>
        <strong>{ticket.subject}</strong>
        <div className="queue-item-bottom">
          <PriorityPill priority={ticket.priority} provisional={ticket.priority_confirmation_required} />
          {ticket.priority_review_due_at && <span>
            {priorityReviewOverdue(ticket, now) ? 'Overdue since ' : 'Confirm by '}
            <time dateTime={ticket.priority_review_due_at}>{new Date(ticket.priority_review_due_at).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })}</time>
          </span>}
        </div>
      </button>)}</div>
      {!ordered.length && !refreshFailed && <div className="empty-state compact"><CheckCircle2 size={22} /><strong>Queue is clear</strong></div>}
    </div>
    {current ? <TriageReviewCard ticket={current} onReview={complete} /> :
      <div className="panel empty-state"><BrainCircuit size={24} /><strong>Select a ticket to review</strong></div>}
  </div>
}

function TriageReviewCard({ ticket, onReview }: { ticket: Ticket; onReview: (ticket: Ticket, action: 'approve' | 'override', changes?: ReviewChanges) => Promise<void> }) {
  return <div className="panel review-card"><div className="review-header"><div><div className="panel-kicker">Recommendation review</div><h2>{ticket.id}</h2></div><StatusPill status={ticket.status} /></div><div className="review-subject"><span className={cx('priority-indicator', `indicator-${ticket.priority.toLowerCase()}`)} /><div><h3>{ticket.subject}</h3><span>{ticket.customer_name} · {ticket.channel} · {formatRelativeDate(ticket.created_at)}</span></div></div><div className="ticket-description">{ticket.description}</div><div className="prediction-grid"><Prediction label="Category" value={ticket.category} confidence={ticket.confidence} />{ticket.priority_confirmation_required ? <div><strong>Advisory priority</strong><p>{ticket.recommended_priority ?? 'Unavailable'} · Pending confirmation</p></div> : <Prediction label="Priority" value={ticket.priority} confidence={ticket.confidence} />}<Prediction label="Sentiment" value={ticket.sentiment} confidence={ticket.confidence} /><Prediction label="Department" value={ticket.recommended_department ?? ticket.department} confidence={ticket.confidence} /></div><div className="review-policy"><ShieldCheck size={16} /><span>{ticket.priority === 'Critical' ? 'Critical incident requires agent review.' : 'Confirm the recommendation before assignment.'}</span></div><ReviewControls key={ticket.id} ticket={ticket} onReview={onReview} /></div>
}

function Prediction({ label, value, confidence }: { label: string; value: string; confidence: number }) {
  return <div className="prediction-card"><span>{label}</span><strong>{value}</strong><div className="confidence-bar"><i style={{ width: `${confidence * 100}%` }} /></div><small>{Math.round(confidence * 100)}% confidence</small></div>
}

function SLAMonitoring({ dashboard, tickets, onSelect }: { dashboard: Dashboard; tickets: Ticket[]; onSelect: (ticket: Ticket) => void }) {
  const atRisk = tickets.filter((ticket) => !['Resolved', 'Closed'].includes(ticket.status) && (ticket.sla_breached || ticket.priority === 'Critical' || ticket.status === 'Escalated' || priorityReviewOverdue(ticket, Date.now()) || (!ticket.first_response_at && new Date(ticket.sla_due_at).getTime() - Date.now() <= 60 * 60 * 1000)))
  return <div className="content-stack"><section className="metric-grid three"><MetricCard label="Compliance rate" value={formatPercent(dashboard.sla_compliance_rate)} meta="Measured from tracked events" icon={Gauge} tone="blue" /><MetricCard label="At risk / breached" value={String(atRisk.length)} meta="Requires queue review" icon={AlertTriangle} tone="rose" /><MetricCard label="Avg. resolution" value={dashboard.average_resolution_hours ? `${dashboard.average_resolution_hours}h` : '—'} meta="Resolved and closed tickets" icon={Clock} tone="amber" /></section><div className="panel table-panel full-panel"><div className="panel-header"><div><div className="panel-kicker">SLA watchlist</div><h2>Tickets requiring attention</h2></div><span className="queue-badge"><span /> Live monitoring</span></div><TicketTable tickets={atRisk} onSelect={onSelect} emptyMessage="No tickets are currently at risk." /></div><div className="policy-grid"><div className="panel policy-card"><div className="policy-heading"><Clock size={17} /><strong>Response targets</strong></div><div className="policy-row"><span>Critical</span><b>1 hour</b></div><div className="policy-row"><span>High</span><b>4 hours</b></div><div className="policy-row"><span>Medium</span><b>12 hours</b></div><div className="policy-row"><span>Low</span><b>24 hours</b></div></div><div className="panel policy-card accent"><div className="policy-heading"><ShieldCheck size={17} /><strong>Policy note</strong></div><p>Targets are proposed business assumptions and remain configurable. Confirm them with service owners before using them as contractual SLAs.</p></div></div></div>
}

function AnalyticsPage({ dashboard }: { dashboard: Dashboard }) {
  const classificationValue = dashboard.classification_accuracy === null ? '—' : `${(dashboard.classification_accuracy * 100).toFixed(1)}%`
  const classificationState = dashboard.classification_accuracy === null ? 'Needs verified labels' : `Measured on ${dashboard.verified_label_count.toLocaleString()} rows`
  return <div className="content-stack"><div className="analytics-grid"><div className="panel chart-panel large"><div className="panel-header"><div><div className="panel-kicker">Service demand</div><h2>Ticket volume by day</h2></div><button className="button secondary" type="button" onClick={() => downloadCsv('supportiq-volume.csv', dashboard.volume_by_day.map((item) => ({ day: item.day, tickets: item.tickets })))}><Download size={15} /> Export CSV</button></div><div className="large-chart"><ResponsiveContainer width="100%" height="100%"><BarChart data={dashboard.volume_by_day} margin={{ top: 10, right: 10, left: -18, bottom: 0 }}><CartesianGrid vertical={false} stroke="#e7edf5" /><XAxis dataKey="day" tickLine={false} axisLine={false} tick={{ fill: '#8996aa', fontSize: 11 }} /><YAxis tickLine={false} axisLine={false} tick={{ fill: '#8996aa', fontSize: 11 }} allowDecimals={false} /><Tooltip content={<ChartTooltip />} /><Bar dataKey="tickets" fill="#6684f2" radius={[5, 5, 0, 0]} barSize={24} /></BarChart></ResponsiveContainer></div></div><div className="panel chart-panel sentiment-panel"><div className="panel-header"><div><div className="panel-kicker">Customer signals</div><h2>Sentiment mix</h2></div></div><div className="pie-wrap"><ResponsiveContainer width="100%" height="100%"><PieChart><Pie data={dashboard.sentiment_trend} dataKey="tickets" nameKey="sentiment" innerRadius={54} outerRadius={78} paddingAngle={4}>{dashboard.sentiment_trend.map((item, index) => <Cell key={item.sentiment} fill={['#19b7a4', '#6684f2', '#e36b84'][index]} />)}</Pie><Tooltip /></PieChart></ResponsiveContainer><div className="pie-center"><strong>{dashboard.total_tickets}</strong><span>tickets</span></div></div><div className="sentiment-legend">{dashboard.sentiment_trend.map((item, index) => <div key={item.sentiment}><span style={{ backgroundColor: ['#19b7a4', '#6684f2', '#e36b84'][index] }} />{item.sentiment}<strong>{item.tickets}</strong></div>)}</div></div></div><div className="panel table-panel full-panel"><div className="panel-header"><div><div className="panel-kicker">Reporting readiness</div><h2>Available business measures</h2></div></div><div className="measure-list"><Measure name="SLA compliance" value={formatPercent(dashboard.sla_compliance_rate)} state="Measured" /><Measure name="First response time" value={dashboard.average_first_response_minutes ? `${dashboard.average_first_response_minutes} min` : '—'} state="Measured" /><Measure name="Classification accuracy" value={classificationValue} state={classificationState} /><Measure name="Customer satisfaction" value="Not available" state="Needs feedback data" /></div></div></div>
}

function Measure({ name, value, state }: { name: string; value: string; state: string }) {
  return <div className="measure-row"><div><strong>{name}</strong><span>{state}</span></div><b>{value}</b><ChevronRight size={16} className="muted-icon" /></div>
}

function KnowledgeBasePage({ documents }: { documents: KnowledgeBaseDocument[] }) {
  const [search, setSearch] = useState('')
  const visibleDocuments = documents.filter((document) => `${document.id} ${document.title} ${document.category} ${document.summary}`.toLowerCase().includes(search.trim().toLowerCase()))
  return <div className="content-stack"><div className="panel kb-toolbar"><div className="filter-search"><Search size={16} /><input aria-label="Search source documents" placeholder="Search source documents" value={search} onChange={(event) => setSearch(event.target.value)} /></div></div><div className="kb-grid">{visibleDocuments.map((document) => <div className="panel kb-card" key={document.id}><div className="kb-card-top"><span className="document-icon"><BookOpenText size={17} /></span><span className="kb-category">{document.category}</span></div><h3>{document.title}</h3><p>{document.summary}</p><div className="kb-card-footer"><span>{document.id} · Updated {formatRelativeDate(document.updated_at)}</span></div></div>)}{!visibleDocuments.length && <div className="panel empty-state"><BookOpenText size={24} /><strong>No matching source documents</strong><span>Try another search or start the API to load the demo knowledge base.</span></div>}</div><div className="notice info"><Sparkles size={17} /><span>RAG responses should always display source references and remain in draft state until an agent approves them.</span></div></div>
}

function AuditLogsPage({ logs }: { logs: Array<{ id: string; ticket_id: string | null; action: string; actor: string; details: string; created_at: string }> }) {
  return <div className="content-stack"><div className="panel table-panel full-panel"><div className="panel-header"><div><div className="panel-kicker">Traceability</div><h2>Recent activity</h2></div><button className="button secondary" type="button" onClick={() => downloadCsv('supportiq-audit-log.csv', logs.map((log) => ({ id: log.id, ticket_id: log.ticket_id, action: log.action, actor: log.actor, details: log.details, created_at: log.created_at })))} disabled={!logs.length}><Download size={15} /> Export log</button></div><div className="audit-list">{logs.map((log) => <div className="audit-row" key={log.id}><div className="audit-icon"><Activity size={16} /></div><div className="audit-main"><strong>{log.action}{log.ticket_id && <span> · {log.ticket_id}</span>}</strong><p>{log.details}</p><span>{log.actor} · {formatRelativeDate(log.created_at)}</span></div><ChevronRight size={16} className="muted-icon" /></div>)}{!logs.length && <div className="empty-state"><FileText size={24} /><strong>No audit events loaded</strong><span>Start the API to view the demo audit trail.</span></div>}</div></div></div>
}

function BusinessImpactPage({ dashboard }: { dashboard: Dashboard | null }) {
  const tickets = dashboard?.total_tickets ?? 0
  const automation = dashboard?.ai_automation_coverage ?? 0
  const [inputs, setInputs] = useState<RoiInputs>({
    ticketsPerDay: 1000,
    operatingDaysPerYear: 260,
    manualMinutesPerTicket: 8,
    assistedMinutesPerTicket: 2,
    eligibleAutomationRate: 0.7,
    humanReviewMinutesPerTicket: 1,
    hourlyLaborCost: 35,
    annualSoftwareCost: 18000,
    annualMaintenanceCost: 12000,
    annualAiServiceCost: 6000,
    annualInfrastructureCost: 9000,
    implementationCost: 50000,
  })
  const result = useMemo(() => calculateRoi(inputs), [inputs])
  const money = (value: number) => new Intl.NumberFormat('en-CA', { style: 'currency', currency: 'CAD', maximumFractionDigits: 0 }).format(value)
  const number = (value: number) => new Intl.NumberFormat('en-CA', { maximumFractionDigits: 1 }).format(value)
  const update = (key: keyof RoiInputs, value: string) => setInputs((current) => ({ ...current, [key]: Number(value) || 0 }))
  const workflowData = [
    { workflow: 'Manual', minutes: result.manualMinutesPerTicket },
    { workflow: 'AI-assisted', minutes: result.assistedMinutesPerTicket },
  ]
  const inputFields: Array<[keyof RoiInputs, string]> = [
    ['ticketsPerDay', 'Tickets per day'],
    ['operatingDaysPerYear', 'Operating days per year'],
    ['manualMinutesPerTicket', 'Manual triage minutes'],
    ['assistedMinutesPerTicket', 'AI-assisted minutes'],
    ['humanReviewMinutesPerTicket', 'Human review overhead (minutes)'],
    ['hourlyLaborCost', 'Employee cost per hour'],
    ['annualSoftwareCost', 'Annual software cost'],
    ['annualMaintenanceCost', 'Annual maintenance cost'],
    ['annualAiServiceCost', 'Annual AI service cost'],
    ['annualInfrastructureCost', 'Annual infrastructure cost'],
    ['implementationCost', 'Implementation cost'],
  ]

  return <div className="content-stack"><div className="impact-banner"><div className="impact-banner-icon"><TrendingUp size={22} /></div><div><div className="panel-kicker">Value hypothesis</div><h2>Make support capacity visible</h2><p>Explore a scenario using explicit assumptions. These figures are not measured benefits, approved targets or a finance forecast.</p></div></div><div className="impact-grid"><div className="panel impact-card"><span className="impact-label">Tickets in current view</span><strong>{tickets}</strong><p>Observed in the connected service.</p></div><div className="panel impact-card"><span className="impact-label">Current review policy</span><strong>{automation}%</strong><p>Operational coverage, not a quality claim.</p></div><div className="panel impact-card"><span className="impact-label">Expected scenario hours saved</span><strong>{number(result.annualHoursSaved)}</strong><p>Calculated from the assumptions below.</p></div></div><div className="roi-layout"><div className="panel roi-inputs"><div className="panel-header"><div><div className="panel-kicker">Hypothetical inputs</div><h2>Scenario assumptions</h2></div><ShieldCheck size={20} className="teal-icon" /></div><div className="roi-grid">{inputFields.map(([key, label]) => <label className="roi-field" key={key}><span>{label}</span><input type="number" min="0" step="1" value={inputs[key]} onChange={(event) => update(key, event.target.value)} /></label>)}<label className="roi-field"><span>AI assistance coverage</span><input type="number" min="0" max="100" step="5" value={Math.round(inputs.eligibleAutomationRate * 100)} onChange={(event) => update('eligibleAutomationRate', String(Number(event.target.value) / 100))} /><small>Enter a percentage from 0 to 100.</small></label></div></div><div className="panel roi-results"><div className="panel-kicker">Illustrative expected result</div><h2>First-year scenario</h2><div className="roi-result-list"><div className="roi-result"><span>Annual tickets</span><strong>{number(result.annualTickets)}</strong></div><div className="roi-result"><span>Annual hours saved</span><strong>{number(result.annualHoursSaved)}</strong></div><div className="roi-result"><span>Human review hours</span><strong>{number(result.annualHumanReviewHours)}</strong></div><div className="roi-result"><span>Capacity value</span><strong>{money(result.annualCapacityValue)}</strong></div><div className="roi-result"><span>Annual operating costs</span><strong>{money(result.annualOperatingCosts)}</strong></div><div className="roi-result"><span>First-year net benefit</span><strong className={result.firstYearNetBenefit >= 0 ? 'positive-value' : 'negative-value'}>{money(result.firstYearNetBenefit)}</strong></div><div className="roi-result"><span>Illustrative ROI</span><strong>{result.firstYearRoiPercent === null ? 'N/A' : `${Math.round(result.firstYearRoiPercent)}%`}</strong></div><div className="roi-result"><span>Payback period</span><strong>{result.paybackMonths === null ? 'N/A' : `${result.paybackMonths.toFixed(1)} months`}</strong></div></div><div className="notice info"><AlertCircle size={16} /><span>Capacity value is not the same as cash savings. Validate ticket volumes, handle time, labour cost, adoption, quality thresholds and run costs with process owners.</span></div></div></div><div className="analytics-grid"><div className="panel chart-panel large"><div className="panel-header"><div><div className="panel-kicker">Workflow comparison</div><h2>Minutes per ticket</h2></div></div><div className="large-chart"><ResponsiveContainer width="100%" height="100%"><BarChart data={workflowData} margin={{ top: 10, right: 10, left: -18, bottom: 0 }}><CartesianGrid vertical={false} stroke="#e7edf5" /><XAxis dataKey="workflow" tickLine={false} axisLine={false} tick={{ fill: '#8996aa', fontSize: 11 }} /><YAxis tickLine={false} axisLine={false} tick={{ fill: '#8996aa', fontSize: 11 }} allowDecimals={false} /><Tooltip /><Bar dataKey="minutes" fill="#19b7a4" radius={[5, 5, 0, 0]} barSize={34} /></BarChart></ResponsiveContainer></div></div><div className="panel roi-results"><div className="panel-kicker">Sensitivity view</div><h2>Three scenarios</h2><div className="roi-scenario-list">{result.scenarios.map((scenario) => <div className="roi-scenario" key={scenario.name}><div><strong>{scenario.name}</strong><span>{number(scenario.annualHoursSaved)} hours saved · {money(scenario.annualOperatingCosts)} operating costs</span></div><b className={scenario.firstYearNetBenefit >= 0 ? 'positive-value' : 'negative-value'}>{scenario.roiPercent === null ? 'N/A' : `${Math.round(scenario.roiPercent)}% ROI`}</b></div>)}</div></div></div><div className="panel assumption-panel"><div className="panel-header"><div><div className="panel-kicker">Consulting lens</div><h2>What to validate next</h2></div><ShieldCheck size={20} className="teal-icon" /></div><div className="assumption-list"><div><span>01</span><div><strong>Baseline the current state</strong><p>Measure manual classification time, transfer rate, first response time and SLA breaches by queue.</p></div></div><div><span>02</span><div><strong>Agree the value model</strong><p>Confirm labour cost, ticket volume growth, automation boundaries and quality thresholds with process owners.</p></div></div><div><span>03</span><div><strong>Track benefits after launch</strong><p>Compare a pre-launch baseline with post-launch cohorts and monitor override rate to avoid optimizing for automation alone.</p></div></div></div></div></div>
}

function TicketDrawer({ ticket, canOperate, onClose, onReview, onStatusUpdate, onAssign, onReply }: { ticket: Ticket; canOperate: boolean; onClose: () => void; onReview: (ticket: Ticket, action: 'approve' | 'override', changes?: ReviewChanges) => Promise<void>; onStatusUpdate: (ticketId: string, status: TicketStatus) => Promise<void>; onAssign: (ticketId: string, agentId: number) => Promise<void>; onReply: () => void }) {
  const [saving, setSaving] = useState(false)
  const [history, setHistory] = useState<Array<{ id: number; from_status: string | null; to_status: string; actor: string; reason: string | null; created_at: string }>>([])
  const [agents, setAgents] = useState<Array<{ id: number; name: string; email: string; department: string; is_available: boolean }>>([])
  useEffect(() => {
    let active = true
    const loadDetail = async () => {
      try {
        const loadedHistory = await api.ticketHistory(ticket.id)
        if (active) setHistory(loadedHistory)
      } catch {
        if (active) setHistory([])
      }
      if (canOperate) {
        try {
          const loadedAgents = await api.agents()
          if (active) setAgents(loadedAgents)
        } catch {
          if (active) setAgents([])
        }
      }
    }
    void loadDetail()
    return () => { active = false }
  }, [ticket.id, ticket.status, ticket.assigned_agent_id, canOperate])

  const updateStatus = async (value: string) => {
    if (value === ticket.status) return
    setSaving(true)
    await onStatusUpdate(ticket.id, value as TicketStatus)
    setSaving(false)
  }

  const assign = async (value: string) => {
    if (!value) return
    setSaving(true)
    await onAssign(ticket.id, Number(value))
    setSaving(false)
  }

  const statusOptions = [ticket.status, ...ticket.allowed_statuses]
  useEffect(() => {
    const closeOnEscape = (event: KeyboardEvent) => { if (event.key === 'Escape') onClose() }
    window.addEventListener('keydown', closeOnEscape)
    return () => window.removeEventListener('keydown', closeOnEscape)
  }, [onClose])
  const reviewable = ['AI Triaged', 'Human Review', 'Escalated'].includes(ticket.status)
  return <div className="drawer-overlay" onClick={onClose}><aside className="ticket-drawer" role="dialog" aria-modal="true" aria-label="Ticket details" onClick={(event) => event.stopPropagation()}><div className="drawer-header"><div><span className="ticket-id">{ticket.id}</span><h2>{ticket.subject}</h2></div><button className="icon-button" onClick={onClose} aria-label="Close ticket"><X size={18} /></button></div><div className="drawer-meta"><PriorityPill priority={ticket.priority} provisional={ticket.priority_confirmation_required} /><StatusPill status={ticket.status} /><span>{formatRelativeDate(ticket.created_at)}</span></div><div className="drawer-section"><div className="drawer-section-label">Customer</div><div className="drawer-customer"><span className="customer-avatar large">{initials(ticket.customer_name)}</span><div><strong>{ticket.customer_name}</strong><span>{ticket.customer_email}</span></div></div></div><div className="drawer-section"><div className="drawer-section-label">Description</div><p className="drawer-description">{ticket.description}</p></div><div className="drawer-section"><div className="drawer-section-label">AI recommendation</div><div className="drawer-recommendation"><div><span>Department</span><strong>{ticket.department}</strong></div><div><span>Sentiment</span><strong>{ticket.sentiment}</strong></div><div><span>Confidence</span><strong>{Math.round(ticket.confidence * 100)}%</strong></div></div></div>{canOperate && <div className="drawer-section"><div className="drawer-section-label">Workflow controls</div><div className="drawer-controls"><label><span>Status</span><select aria-label="Status" value={ticket.status} disabled={saving} onChange={(event) => void updateStatus(event.target.value)}>{statusOptions.map((option) => <option value={option} key={option}>{option}</option>)}</select></label><label><span>Assign to agent</span><select aria-label="Assign to agent" value={ticket.assigned_agent_id ?? ""} disabled={saving || ticket.review_required || ["Closed", "Resolved"].includes(ticket.status) || !agents.length} onChange={(event) => void assign(event.target.value)}><option value="">{agents.length ? 'Choose an agent' : 'Agents unavailable'}</option>{agents.filter((agent) => agent.is_available || agent.id === ticket.assigned_agent_id).map((agent) => <option disabled={!agent.is_available} value={agent.id} key={agent.id}>{agent.name} · {agent.department}</option>)}</select></label></div></div>}<div className="drawer-section"><div className="drawer-section-label">Activity</div><div className="activity-line"><span className="activity-dot" /><div><strong>{ticket.last_activity}</strong><span>{ticket.ai_source}</span></div></div>{history.length > 0 && <div className="drawer-history">{history.slice(-5).reverse().map((event) => <div className="drawer-history-row" key={event.id}><span>{event.from_status ? `${event.from_status} → ` : ''}{event.to_status}</span><small>{event.actor} · {formatRelativeDate(event.created_at)}</small></div>)}</div>}</div>{canOperate && reviewable && <ReviewControls key={ticket.id} ticket={ticket} onReview={onReview} />}
    <TicketConversation key={ticket.id} ticketId={ticket.id} status={ticket.status} staff={canOperate} onReply={onReply} /></aside></div>
}

export default App
