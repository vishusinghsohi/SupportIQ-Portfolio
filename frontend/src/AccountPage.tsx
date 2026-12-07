import { useEffect, useState, type FormEvent } from 'react'
import { api } from './api'
import { ProductFrame, portfolioMode } from './ProductSite'
import { useAuthOptions } from './authOptions'

export function AccountPage() {
  const [action] = useState(() => {
    const [, purpose, token] = window.location.hash.match(/^#(register|reset|invite)=([A-Za-z0-9_-]{32,100})$/) ?? []
    return { purpose: token ? purpose : new URLSearchParams(window.location.search).get('step'), token,
      invalidLink: Boolean(window.location.hash && !token) }
  })
  useEffect(() => {
    if (action.token || action.invalidLink) window.history.replaceState(null, '', window.location.pathname)
  }, [action.token, action.invalidLink])
  const options = useAuthOptions()
  const [email, setEmail] = useState('')
  const [name, setName] = useState('')
  const [organization, setOrganization] = useState('')
  const [password, setPassword] = useState('')
  const [confirmation, setConfirmation] = useState('')
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const invitation = action.purpose === 'invite' && Boolean(action.token)
  const resetting = action.purpose === 'reset'
  const completing = Boolean(action.token)
  const title = invitation ? 'Accept workspace invitation' : resetting ? (completing ? 'Set a new password' : 'Reset your password')
    : completing ? 'Verify your email' : 'Create your SupportIQ account'

  if (action.invalidLink || (!invitation && (!options || !(resetting ? options.password_recovery : options.registration)))) {
    return <ProductFrame><main className="product-prose account-panel">
      <h1>{action.invalidLink ? 'Invalid account link' : title}</h1>
      {action.invalidLink ? <p>Request a new link from the account page or ask the person who invited you.</p>
        : !options ? <p role="status">Checking account availability…</p>
        : <p>{resetting ? 'Password recovery is currently unavailable.' : 'Registration is currently invite-only.'}</p>}
      <p><a href="/app">Log in to SupportIQ</a>{portfolioMode && <> · <a href="/contact">Reviewer access</a></>}</p>
    </main></ProductFrame>
  }

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (completing && !invitation && password !== confirmation) {
      setError('Enter the same password in both fields.')
      return
    }
    setBusy(true)
    setError('')
    try {
      if (invitation) await api.acceptInvitation(action.token, name, password)
      else if (resetting && completing) await api.confirmReset(action.token, password)
      else if (completing) await api.verifyEmail(action.token, password)
      else if (resetting) await api.requestReset(email)
      else await api.register(email, name, organization)
      setMessage(completing ? (resetting ? 'Password updated. Log in with your new password.' : 'Your account is ready. Log in to open your workspace.')
        : 'If the address is eligible, you’ll receive an email with the next step. Check your spam folder if it does not arrive.')
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : 'Unable to complete account action.')
    } finally {
      setBusy(false)
    }
  }

  const button = invitation ? 'Accept invitation' : completing ? (resetting ? 'Save new password' : 'Verify and create account')
    : resetting ? 'Send password reset link' : 'Send verification link'

  return <ProductFrame><main className="product-prose account-panel"><div className="product-eyebrow">SupportIQ account</div>
    <h1>{title}</h1>
    {!message && <p>{invitation ? 'Use your existing password if you already have a SupportIQ account.'
      : completing ? 'Choose a password with at least 14 characters.'
      : resetting ? 'Enter the email address you use to log in.'
      : 'Verify your email to explore your own workspace. Use fictional names and records in the workspace.'}</p>}
    {message ? <p role="status">{message}</p> : <form className="product-form" onSubmit={submit}>
      {!completing && <label>Email<input type="email" autoComplete="email" value={email} required onChange={(event) => setEmail(event.target.value)} /></label>}
      {(invitation || (!resetting && !completing)) && <label>{portfolioMode ? 'Fictional display name' : 'Full name'}<input autoComplete={portfolioMode ? 'off' : 'name'} required maxLength={100} value={name} onChange={(event) => setName(event.target.value)} /></label>}
      {!resetting && !completing && <label>{portfolioMode ? 'Fictional workspace name' : 'Organization'}<input autoComplete={portfolioMode ? 'off' : 'organization'} required minLength={2} maxLength={100} value={organization} onChange={(event) => setOrganization(event.target.value)} /></label>}
      {completing && <label>{invitation ? 'Existing or new account password' : 'Choose a password'}
        <input type="password" autoComplete={invitation ? 'current-password' : 'new-password'} minLength={14} maxLength={200} required value={password} onChange={(event) => setPassword(event.target.value)} /></label>}
      {completing && !invitation && <label>Confirm password<input type="password" autoComplete="new-password" minLength={14} maxLength={200} required value={confirmation} onChange={(event) => setConfirmation(event.target.value)} /></label>}
      {error && <p className="account-error" role="alert">{error}</p>}
      <button className="product-button" type="submit" disabled={busy}>{busy ? 'Working…' : button}</button>
    </form>}
    <p><a href="/app">Log in to SupportIQ</a></p></main></ProductFrame>
}
