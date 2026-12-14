import { useQueryClient } from '@tanstack/react-query'
import { BarChart3, Database, FlaskConical, LayoutDashboard, ListChecks, LogOut, MessageSquare, Moon, Search, Sun } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Navigate, NavLink, Outlet, useLocation, useNavigate } from 'react-router'
import { auth } from '@/api/client'
import { Loading } from '@/components/states'
import { Button } from '@/components/ui/button'
import { selectDataset, useDatasets, useSelectedDataset } from '@/lib/dataset'
import { useSession } from '@/lib/session'
import { applyTheme, currentTheme, type Theme } from '@/lib/theme'

const NAV = [
  { to: '/', label: 'Overview', icon: LayoutDashboard },
  { to: '/findings', label: 'Findings', icon: Search },
  { to: '/ask', label: 'Ask', icon: MessageSquare },
  { to: '/rules', label: 'Rules', icon: ListChecks },
  { to: '/evaluation', label: 'Evaluation', icon: FlaskConical },
  { to: '/datasets', label: 'Datasets', icon: Database },
]

function DatasetPicker() {
  const { data, isFetching } = useDatasets()
  const [selected] = useSelectedDataset()
  const items = data?.items

  // Nothing picked yet (or the pick was deleted): fall back to the newest dataset.
  // Wait for a refetch to settle: a dataset created a moment ago is not in the cached list yet.
  useEffect(() => {
    if (!isFetching && items?.length && !items.some((d) => d.id === selected)) selectDataset(items[0].id)
  }, [items, selected, isFetching])

  if (!items?.length) return null
  return (
    <label className="flex min-w-0 items-center gap-2 text-sm">
      <span className="text-muted-foreground">Dataset</span>
      <select
        className="h-8 w-full max-w-64 min-w-0 truncate rounded-lg border border-input bg-background px-2 text-sm outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
        value={selected ?? ''}
        onChange={(e) => selectDataset(Number(e.target.value))}
      >
        {items.map((d) => (
          <option key={d.id} value={d.id}>
            {d.name}
            {items.some((other) => other.name === d.name && other.id !== d.id) && ` (#${d.id})`}
          </option>
        ))}
      </select>
    </label>
  )
}

export function AppShell() {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [theme, setTheme] = useState<Theme>(currentTheme)

  const toggleTheme = () => {
    const next = theme === 'dark' ? 'light' : 'dark'
    applyTheme(next)
    setTheme(next)
  }
  const logout = () => {
    auth.clear()
    queryClient.clear()
    navigate('/login', { replace: true })
  }

  return (
    <div className="flex min-h-svh">
      <a href="#main" className="sr-only z-20 rounded-md bg-primary text-sm text-primary-foreground focus:not-sr-only focus:absolute focus:top-2 focus:left-2 focus:px-3 focus:py-2">
        Skip to content
      </a>
      <aside className="sticky top-0 hidden h-svh w-56 shrink-0 flex-col border-r bg-sidebar p-3 md:flex">
        <div className="mb-6 flex items-center gap-2 px-2 pt-1 text-lg font-semibold tracking-tight">
          <BarChart3 className="size-5" aria-hidden /> LedgerIQ
        </div>
        <nav className="grid gap-0.5" aria-label="Main">
          {NAV.map(({ to, label, icon: Icon }) => (
            <NavLink
              key={to}
              to={to}
              end={to === '/'}
              className={({ isActive }) =>
                `flex items-center gap-2 rounded-md px-2 py-1.5 text-sm transition-colors ${
                  isActive ? 'bg-sidebar-accent font-medium text-sidebar-accent-foreground' : 'text-muted-foreground hover:bg-sidebar-accent/60 hover:text-foreground'
                }`
              }
            >
              <Icon className="size-4" aria-hidden /> {label}
            </NavLink>
          ))}
        </nav>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-10 flex min-h-14 flex-wrap items-center justify-between gap-x-4 gap-y-2 border-b bg-background/90 px-4 py-2 backdrop-blur md:px-6">
          {/* shortcut: on small screens the sidebar is hidden and the links below take its place, no drawer. */}
          <nav className="order-last flex w-full justify-between gap-2 overflow-x-auto text-sm [scrollbar-width:none] md:hidden" aria-label="Main (mobile)">
            {NAV.map(({ to, label }) => (
              <NavLink key={to} to={to} end={to === '/'} className={({ isActive }) => (isActive ? 'font-medium' : 'text-muted-foreground')}>
                {label}
              </NavLink>
            ))}
          </nav>
          <div className="ml-auto flex min-w-0 items-center gap-2">
            <DatasetPicker />
            <Button variant="ghost" size="icon" onClick={toggleTheme} aria-label={theme === 'dark' ? 'Use light theme' : 'Use dark theme'}>
              {theme === 'dark' ? <Sun /> : <Moon />}
            </Button>
            {auth.token() && (
              <Button variant="ghost" size="icon" onClick={logout} aria-label="Sign out">
                <LogOut />
              </Button>
            )}
          </div>
        </header>
        <main id="main" tabIndex={-1} className="outline-none mx-auto w-full max-w-6xl flex-1 p-4 md:p-8">
          <Outlet />
        </main>
      </div>
    </div>
  )
}

export function RequireAuth() {
  const { pathname, search } = useLocation()
  const session = useSession()
  if (session === 'checking') return <Loading />
  return session === 'in' ? <AppShell /> : <Navigate to="/login" state={{ from: pathname + search }} replace />
}
