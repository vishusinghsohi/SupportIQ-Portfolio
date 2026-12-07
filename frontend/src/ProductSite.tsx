import { ArrowRight, BarChart3, BookOpen, CheckCircle2, Clock, Inbox, Layers, ShieldCheck } from 'lucide-react'
import type { ReactNode } from 'react'
import { useAuthOptions } from './authOptions'

export const productAtRoot = import.meta.env.VITE_PRODUCT_SITE === 'true'
export const portfolioMode = import.meta.env?.VITE_PORTFOLIO_MODE === 'true'
const home = productAtRoot ? '/' : '/product'
const contact = import.meta.env.VITE_BETA_CONTACT as string | undefined
function useAccessLink() {
  const options = useAuthOptions()
  return options?.registration
    ? { href: '/account?step=start', text: 'Create an account' }
    : { href: '/contact', text: portfolioMode ? 'Reviewer access' : 'Contact' }
}
const features = [
  { icon: Inbox, title: 'One support queue', copy: 'Capture requests, track conversations and give every ticket a clear owner.' },
  { icon: Layers, title: 'AI-assisted triage', copy: 'Review suggested priority and routing before assigning work. Incident rules escalate critical reports independently.' },
  { icon: Clock, title: 'First-response SLAs', copy: 'See deadlines by priority and measure when a customer actually received a reply.' },
  { icon: BookOpen, title: 'Answers from your knowledge base', copy: 'Draft replies with source references. An agent approves each draft before publication.' },
  { icon: ShieldCheck, title: 'Workspace controls', copy: 'Use organization memberships, role permissions and audit history to govern support work.' },
  { icon: BarChart3, title: 'Operational analytics', copy: 'Track volume, reviews, response time and SLA outcomes inside your workspace.' },
]

function Header() {
  const access = useAccessLink()
  return <header className="product-header">
    <a className="product-brand" href={home}>Support<span>IQ</span></a>
    <nav aria-label="Product navigation">
      <a href={home + '#features'}>Features</a><a href={home + '#how'}>How it works</a><a href="/contact">Contact</a>
    </nav>
    <div className="product-nav-actions"><a href="/app">Log in</a><a className="product-button small" href={access.href}>{access.text}</a></div>
  </header>
}

export function ProductFrame({ children }: { children: ReactNode }) {
  return <div className="product-site">
    <Header />
    {children}
    <footer className="product-footer"><a className="product-brand" href={home}>Support<span>IQ</span></a>
      <nav aria-label="Product information"><a href="/contact">Contact</a><a href="/privacy">Privacy</a><a href="/terms">Terms</a></nav>
    </footer>
  </div>
}

const faq = [
  ['Does AI send customer replies?', 'An agent must approve and separately publish each draft. Source references stay with the draft so the reviewer can check the guidance.'],
  ['Can teams share a SupportIQ account?', 'Each organization has its own workspace and invites people into roles. Use individual accounts so decisions and access can be reviewed.'],
  ['Do I need a cloud AI provider?', 'No. Retrieval-only drafting is the default. Any external generation requires an explicitly configured provider and a reviewed data-handling policy.'],
  portfolioMode
    ? ['How do I try the portfolio?', 'Verify your email when registration is available, or use a private invitation. Your fictional workspace is separate from those of other reviewers.']
    : ['What does beta mean?', 'The initial release has limited scope and may change. Use the contact page to ask about participation and supported use cases.'],
]

export function ProductSite() {
  const access = useAccessLink()
  const page = window.location.pathname
  if (page === '/contact') return <ProductFrame><main className="product-prose">
    <div className="product-eyebrow">{portfolioMode ? 'Acadia University student portfolio' : 'SupportIQ beta'}</div><h1>{portfolioMode ? 'Reviewer access' : 'Contact'}</h1>
    {portfolioMode
      ? <p>{access.href.startsWith('/account') ? 'Create an account and verify your email to try the customer and agent views in your own fictional workspace.'
        : 'Ask the project owner for private staff and customer invitations. Use each link once to set a password. Open the two accounts in separate browser profiles.'}</p>
      : <p>Get help with beta participation or ask about workspace onboarding and data handling.</p>}
    {contact ? <a className="product-button" href={`mailto:${contact}`}>{portfolioMode ? 'Email the project owner' : 'Email beta support'} <ArrowRight size={16} /></a>
      : !portfolioMode && <p>Ask the operator who invited you for the beta support contact. If you already have an account, use your workspace’s ticket form for support requests.</p>}
    {access.href.startsWith('/account') && <p><a href={access.href}>{access.text}</a></p>}
    <a href="/app">Open SupportIQ</a>
  </main></ProductFrame>
  if (page === '/privacy') return <ProductFrame><main className="product-prose">
    {portfolioMode && <p>Use fictional names and support records only. Never enter personal or confidential business information. Each reviewer gets a separate workspace with limited access. Contact the project owner to request access removal.</p>}
    <div className="product-eyebrow">Beta · draft for operator review</div><h1>Privacy notice</h1>
    <h2>What the workspace stores</h2><p>SupportIQ processes account details, workspace membership, support requests and comments, system audit events, and submitted feedback to operate the workspace.</p>
    <h2>Drafting and service providers</h2><p>Retrieval is scoped to your workspace. The beta defaults to retrieval-only drafting. If an operator enables an external generation provider, relevant ticket text and policy excerpts can be sent to that provider after the operator reviews and discloses the configuration.</p>
    <h2>Access and retention</h2><p>Workspace members have access based on their roles. Account deletion revokes sessions and removes the account identity. Workspace ticket records and backups follow the operator’s retention policy. Contact the operator to request access or deletion of information in a ticket.</p>
    <a href="/contact">Contact the beta operator</a></main></ProductFrame>
  if (page === '/terms') return <ProductFrame><main className="product-prose">
    <div className="product-eyebrow">Beta · draft for operator review</div><h1>Beta terms</h1>
    <h2>Access</h2><p>Use the beta only for workspaces you are authorized to access. Protect your account and report suspected unauthorized access to the operator.</p>
    <h2>Support content</h2><p>{portfolioMode ? 'Use only fictional content. This educational deployment is for reviewing the student project.' : 'Submit content you are permitted to share. Keep sensitive information out of the beta unless your organization has approved its use for that data.'}</p>
    <h2>Human review</h2><p>Agents are responsible for checking recommendations, source references and customer communications. Beta features and availability can change.</p>
    <a href="/contact">Contact the beta operator</a></main></ProductFrame>
  return <ProductFrame><main>
    <section className="product-hero">
      <div className="product-hero-copy"><div className="product-eyebrow"><span /> {portfolioMode ? 'Acadia University student portfolio' : 'Early access beta'}</div>
        <h1>Support decisions your team can stand behind.</h1>
        <p>SupportIQ gives customer support teams one workspace for AI-assisted triage, SLA tracking, and source-linked replies with human approval.</p>
        {portfolioMode && <p>Explore a fictional support workflow. AI suggests priority and routing and can miss urgent incidents. Staff confirm priority and approve replies before publication.</p>}
        <div className="product-hero-actions"><a className="product-button" href={access.href}>{access.text} <ArrowRight size={19} /></a>
          <a className="product-secondary" href="#how">See how it works</a></div></div>
      <section className="product-preview" aria-label="Illustrative support workflow">
        <div className="preview-top"><div><div className="preview-kicker">WORKSPACE PREVIEW</div><strong>Support operations</strong></div><div className="preview-indicator"><span /> Review required</div></div>
        <div className="preview-line"><Inbox size={18}/><div><strong>Duplicate subscription charge</strong><small>Billing and Finance</small></div><span className="preview-label">Intake</span></div>
        <div className="preview-line"><Clock size={18}/><div><strong>Workspace access disruption</strong><small>Incident Management</small></div><span className="preview-label orange">Escalation</span></div>
        <div className="preview-policy"><div><ShieldCheck size={19}/><strong>Agent approves the response</strong></div><p>The draft links to billing guidance for the reviewer.</p><span><BookOpen size={14}/> Billing policy</span></div>
      </section>
    </section>
    <section id="features" className="product-section"><div className="product-eyebrow">Product capabilities</div>
      <h2>From intake to resolution</h2><div className="product-features">{features.map(({icon: Icon, title, copy}) => <article key={title}>
        <Icon size={23}/><h3>{title}</h3><p>{copy}</p>
      </article>)}</div></section>
    <section id="how" className="product-section product-flow"><div className="product-eyebrow">How it works</div>
      <h2>Give each decision an owner</h2><ol><li><Inbox size={20}/> Capture the request in the customer portal.</li>
      <li><Layers size={20}/> Review triage, assign the ticket and track the SLA.</li>
      <li><CheckCircle2 size={20}/> Approve the reply, resolve the ticket and collect feedback.</li></ol></section>
    <section className="product-section product-faq"><h2>Frequently asked questions</h2>{faq.map(([question, answer]) =>
      <details key={question}><summary>{question}</summary><p>{answer}</p></details>)}</section>
    <section className="product-section product-cta"><h2>{portfolioMode ? 'Explore an isolated workspace' : 'Set up a beta workspace'}</h2><a className="product-button" href={access.href}>{access.text} <ArrowRight size={18}/></a></section>
  </main></ProductFrame>
}
