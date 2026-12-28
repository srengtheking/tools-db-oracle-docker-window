import { StrictMode } from 'react'
import { hydrateRoot } from 'react-dom/client'
import './index.css'
import App from './App.jsx'

// The page is already finished HTML (prerender.js). React takes it over instead of drawing it again
const page = JSON.parse(document.getElementById('page').textContent)

hydrateRoot(
  document.getElementById('root'),
  <StrictMode>
    <App page={page} />
  </StrictMode>,
)
