// Runs before the first paint, so a dark page never flashes white.
var saved = localStorage.getItem('ledgeriq.theme')
if (saved ? saved === 'dark' : matchMedia('(prefers-color-scheme: dark)').matches) document.documentElement.classList.add('dark')
