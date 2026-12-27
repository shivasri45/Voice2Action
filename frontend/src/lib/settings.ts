import type { ExplanationLanguage } from '../types/innovations'

export interface UserPreferences {
  preferredLanguage: ExplanationLanguage
  defaultTimezone: string
  voiceFeedbackEnabled: boolean
  theme: 'dark' | 'light'
  reducedMotion: boolean
}

const STORAGE_KEY = 'v2a_user_preferences_v1'

export function getDefaultPreferences(): UserPreferences {
  const browserTz =
    typeof Intl !== 'undefined'
      ? Intl.DateTimeFormat().resolvedOptions().timeZone || 'Asia/Kolkata'
      : 'Asia/Kolkata'
  return {
    preferredLanguage: 'hinglish',
    defaultTimezone: browserTz,
    voiceFeedbackEnabled: true,
    theme: 'dark',
    reducedMotion: false,
  }
}

export function loadPreferences(): UserPreferences {
  const defaults = getDefaultPreferences()
  if (typeof window === 'undefined') return defaults
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY)
    if (!raw) return defaults
    const parsed = JSON.parse(raw) as Partial<UserPreferences>
    return {
      preferredLanguage: parsed.preferredLanguage ?? defaults.preferredLanguage,
      defaultTimezone: parsed.defaultTimezone ?? defaults.defaultTimezone,
      voiceFeedbackEnabled: parsed.voiceFeedbackEnabled ?? defaults.voiceFeedbackEnabled,
      theme: parsed.theme === 'light' ? 'light' : 'dark',
      reducedMotion: Boolean(parsed.reducedMotion),
    }
  } catch {
    return defaults
  }
}

export function savePreferences(prefs: UserPreferences): void {
  if (typeof window === 'undefined') return
  window.localStorage.setItem(STORAGE_KEY, JSON.stringify(prefs))
}
