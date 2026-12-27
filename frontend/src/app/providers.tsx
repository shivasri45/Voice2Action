import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import {
  createContext,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from 'react'
import {
  loadPreferences,
  savePreferences,
  type UserPreferences,
} from '../lib/settings'

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 10_000,
      retry: 1,
      refetchOnWindowFocus: false,
    },
  },
})

interface PreferencesContextValue {
  preferences: UserPreferences
  updatePreferences: (patch: Partial<UserPreferences>) => void
}

const PreferencesContext = createContext<PreferencesContextValue | null>(null)

export function usePreferences(): PreferencesContextValue {
  const ctx = useContext(PreferencesContext)
  if (!ctx) {
    throw new Error('usePreferences must be used within AppProviders')
  }
  return ctx
}

export function AppProviders({ children }: { children: ReactNode }) {
  const [preferences, setPreferences] = useState<UserPreferences>(loadPreferences)

  useEffect(() => {
    const root = document.documentElement
    root.classList.toggle('light', preferences.theme === 'light')
    root.classList.toggle('reduced-motion', preferences.reducedMotion)
    savePreferences(preferences)
  }, [preferences])

  const updatePreferences = (patch: Partial<UserPreferences>) => {
    setPreferences((prev) => ({ ...prev, ...patch }))
  }

  return (
    <QueryClientProvider client={queryClient}>
      <PreferencesContext.Provider value={{ preferences, updatePreferences }}>
        {children}
      </PreferencesContext.Provider>
    </QueryClientProvider>
  )
}
