import { usePreferences } from '../../app/providers'
import { Card } from '../../components/ui/Primitives'
import type { ExplanationLanguage } from '../../types/innovations'

export function SettingsPage() {
  const { preferences, updatePreferences } = usePreferences()

  return (
    <div className="max-w-2xl space-y-6">
      <Card className="p-6 space-y-5">
        <div>
          <h2 className="text-base font-semibold">Interface Preferences</h2>
          <p className="mt-1 text-xs text-[var(--v2a-muted)]">
            Preferences are stored locally in your browser. API keys and integration secrets are never stored in browser storage.
          </p>
        </div>

        <div className="space-y-4 text-xs">
          <div>
            <label
              htmlFor="pref-language"
              className="block font-medium text-[var(--v2a-text)] mb-1"
            >
              Preferred Interaction Language
            </label>
            <select
              id="pref-language"
              value={preferences.preferredLanguage}
              onChange={(e) =>
                updatePreferences({
                  preferredLanguage: e.target.value as ExplanationLanguage,
                })
              }
              className="w-full rounded-lg border border-[var(--v2a-border)] bg-[var(--v2a-elevated)] px-3 py-2 text-[var(--v2a-text)]"
            >
              <option value="hinglish">Hinglish</option>
              <option value="hi-IN">Hindi (hi-IN)</option>
              <option value="en-IN">English (en-IN)</option>
            </select>
          </div>

          <div>
            <label
              htmlFor="pref-timezone"
              className="block font-medium text-[var(--v2a-text)] mb-1"
            >
              Default IANA Timezone
            </label>
            <input
              id="pref-timezone"
              type="text"
              value={preferences.defaultTimezone}
              onChange={(e) =>
                updatePreferences({ defaultTimezone: e.target.value })
              }
              className="w-full rounded-lg border border-[var(--v2a-border)] bg-[var(--v2a-elevated)] px-3 py-2 text-[var(--v2a-text)]"
            />
          </div>

          <div>
            <label
              htmlFor="pref-theme"
              className="block font-medium text-[var(--v2a-text)] mb-1"
            >
              Theme
            </label>
            <select
              id="pref-theme"
              value={preferences.theme}
              onChange={(e) =>
                updatePreferences({
                  theme: e.target.value === 'light' ? 'light' : 'dark',
                })
              }
              className="w-full rounded-lg border border-[var(--v2a-border)] bg-[var(--v2a-elevated)] px-3 py-2 text-[var(--v2a-text)]"
            >
              <option value="dark">Dark (Default)</option>
              <option value="light">Light</option>
            </select>
          </div>

          <label className="flex items-center gap-2.5 pt-1">
            <input
              type="checkbox"
              checked={preferences.voiceFeedbackEnabled}
              onChange={(e) =>
                updatePreferences({ voiceFeedbackEnabled: e.target.checked })
              }
            />
            <span>Enable Sarvam Bulbul voice feedback controls</span>
          </label>

          <label className="flex items-center gap-2.5">
            <input
              type="checkbox"
              checked={preferences.reducedMotion}
              onChange={(e) =>
                updatePreferences({ reducedMotion: e.target.checked })
              }
            />
            <span>Reduce motion and transitions</span>
          </label>
        </div>
      </Card>
    </div>
  )
}
