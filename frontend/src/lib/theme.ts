import { create } from 'zustand'

export type Theme = 'light' | 'dark'

interface ThemeState {
  theme: Theme
  setTheme: (t: Theme) => void
}

/** public/theme.js picks the initial value (saved choice, else the system setting) before React starts. */
export const useTheme = create<ThemeState>((set) => ({
  theme: document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light',
  setTheme: (theme) => {
    document.documentElement.dataset.theme = theme
    try {
      localStorage.setItem('theme', theme)
    } catch {
      /* storage blocked: the choice lasts until reload */
    }
    set({ theme })
  },
}))
