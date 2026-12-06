import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './flashqc/styles.css'
import FlashApp from './flashqc/FlashApp.jsx'

// FlashQC Digi AI Ads is the client app. The upstream Agentic Ads Studio screens
// (src/App.jsx and src/pages) are kept in the repo but no longer mounted.
createRoot(document.getElementById('root')).render(
  <StrictMode>
    <FlashApp />
  </StrictMode>,
)
