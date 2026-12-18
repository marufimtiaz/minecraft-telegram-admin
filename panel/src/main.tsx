import '@telegram-apps/telegram-ui/dist/styles.css'
import './app.css'
import { AppRoot } from '@telegram-apps/telegram-ui'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { App } from './App'
import { appearance, platform, tg } from './lib/telegram'

tg?.ready()
tg?.expand()

const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: true, staleTime: 2000 } },
})

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <AppRoot className="app" appearance={appearance} platform={platform}>
        <App />
      </AppRoot>
    </QueryClientProvider>
  </StrictMode>,
)
