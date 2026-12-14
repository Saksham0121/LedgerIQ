export type Theme = 'light' | 'dark'

// public/theme.js picks the first theme and reads the same key
export const currentTheme = (): Theme => (document.documentElement.classList.contains('dark') ? 'dark' : 'light')

export function applyTheme(theme: Theme) {
  document.documentElement.classList.toggle('dark', theme === 'dark')
  localStorage.setItem('ledgeriq.theme', theme)
}
