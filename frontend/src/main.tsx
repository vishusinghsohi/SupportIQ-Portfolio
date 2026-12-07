import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'

import App from './App'
import { AccountPage } from './AccountPage'
import { ProductSite, productAtRoot } from './ProductSite'
import './index.css'
import './product.css'

const pathname = window.location.pathname
const isProduct = (pathname === '/' && productAtRoot) || ['/product', '/contact', '/privacy', '/terms'].includes(pathname)

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    {pathname === "/account" ? <AccountPage /> : isProduct ? <ProductSite /> : <App />}
  </StrictMode>,
)
