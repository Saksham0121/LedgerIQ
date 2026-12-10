import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { RouterProvider } from 'react-router/dom'
import { ApiError } from '@/api/client'
import { applyTheme, initialTheme } from '@/lib/theme'
import { router } from '@/router'
import './index.css'

applyTheme(initialTheme())

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 30_000,
      // Retrying a 4xx only repeats the same answer; network blips and 5xx get two more tries.
      retry: (count, error) => count < 2 && !(error instanceof ApiError && error.status < 500 && error.status > 0),
    },
  },
})

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  </StrictMode>,
)
