import './index.css'

import { ErrorBoundary } from '@sentry/react'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'

import { App } from '@/App'
import { CrashScreen } from '@/components/CrashScreen'
import { startErrorTracking } from '@/errorTracking'
import { registerServiceWorker } from '@/push'

startErrorTracking()

const root = document.getElementById('root')
if (!root) throw new Error('Missing #root element')

createRoot(root).render(
  <StrictMode>
    {/* Reports the crash (when error tracking is on) and offers a reload. */}
    <ErrorBoundary fallback={<CrashScreen />}>
      <App />
    </ErrorBoundary>
  </StrictMode>,
)

registerServiceWorker()
