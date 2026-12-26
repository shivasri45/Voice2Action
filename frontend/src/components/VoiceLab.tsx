import { useCallback, useEffect, useRef, useState } from 'react'
import { synthesizeSpeech, transcribeAudio, understandCommand } from '../api/ai'
import type {
  CommandUnderstanding,
  TranscribeResponse,
  TranscriptionMode,
} from '../types/ai'

const MAX_RECORDING_SECONDS = 30

const MIME_CANDIDATES = [
  'audio/webm;codecs=opus',
  'audio/webm',
  'audio/ogg;codecs=opus',
  'audio/mp4',
]

function detectSupportedMimeType(): string | undefined {
  if (typeof MediaRecorder === 'undefined' || !MediaRecorder.isTypeSupported) {
    return undefined
  }
  return MIME_CANDIDATES.find((mime) => MediaRecorder.isTypeSupported(mime))
}

function extensionForMime(mime: string | undefined): string {
  if (!mime) return 'webm'
  if (mime.includes('ogg')) return 'ogg'
  if (mime.includes('mp4')) return 'm4a'
  return 'webm'
}

export function VoiceLab() {
  const [isRecording, setIsRecording] = useState(false)
  const [elapsedSeconds, setElapsedSeconds] = useState(0)
  const [micError, setMicError] = useState<string | null>(null)

  const [recordedBlob, setRecordedBlob] = useState<Blob | null>(null)
  const [recordedMime, setRecordedMime] = useState<string | undefined>(undefined)
  const [recordedUrl, setRecordedUrl] = useState<string | null>(null)

  const [mode, setMode] = useState<TranscriptionMode>('codemix')
  const [languageHint, setLanguageHint] = useState<string>('')
  const [isTranscribing, setIsTranscribing] = useState(false)
  const [transcribeError, setTranscribeError] = useState<string | null>(null)
  const [sttResult, setSttResult] = useState<TranscribeResponse | null>(null)

  const [commandText, setCommandText] = useState('')
  const [isUnderstanding, setIsUnderstanding] = useState(false)
  const [understandError, setUnderstandError] = useState<string | null>(null)
  const [understanding, setUnderstanding] = useState<CommandUnderstanding | null>(null)

  const [ttsLanguage, setTtsLanguage] = useState('hi-IN')
  const [isSynthesizing, setIsSynthesizing] = useState(false)
  const [ttsError, setTtsError] = useState<string | null>(null)
  const [ttsAudioUrl, setTtsAudioUrl] = useState<string | null>(null)

  const recorderRef = useRef<MediaRecorder | null>(null)
  const streamRef = useRef<MediaStream | null>(null)
  const chunksRef = useRef<BlobPart[]>([])
  const timerRef = useRef<number | null>(null)

  const stopTracks = useCallback(() => {
    if (timerRef.current !== null) {
      window.clearInterval(timerRef.current)
      timerRef.current = null
    }
    if (streamRef.current) {
      for (const track of streamRef.current.getTracks()) {
        track.stop()
      }
      streamRef.current = null
    }
  }, [])

  useEffect(() => {
    return () => {
      if (recorderRef.current && recorderRef.current.state !== 'inactive') {
        recorderRef.current.stop()
      }
      stopTracks()
    }
  }, [stopTracks])

  useEffect(() => {
    return () => {
      if (recordedUrl) {
        URL.revokeObjectURL(recordedUrl)
      }
    }
  }, [recordedUrl])

  useEffect(() => {
    return () => {
      if (ttsAudioUrl) {
        URL.revokeObjectURL(ttsAudioUrl)
      }
    }
  }, [ttsAudioUrl])

  const discardRecording = useCallback(() => {
    setRecordedBlob(null)
    setRecordedMime(undefined)
    setRecordedUrl(null)
    setElapsedSeconds(0)
    setTranscribeError(null)
  }, [])

  const stopRecording = useCallback(() => {
    if (recorderRef.current && recorderRef.current.state !== 'inactive') {
      recorderRef.current.stop()
    }
    stopTracks()
    setIsRecording(false)
  }, [stopTracks])

  const startRecording = async () => {
    setMicError(null)
    setTranscribeError(null)

    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') {
      setMicError(
        'Audio recording is not supported in this browser. Use the text input below instead.',
      )
      return
    }

    discardRecording()

    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      streamRef.current = stream
      const mimeType = detectSupportedMimeType()
      const recorder = mimeType
        ? new MediaRecorder(stream, { mimeType })
        : new MediaRecorder(stream)

      chunksRef.current = []
      recorder.ondataavailable = (event: BlobEvent) => {
        if (event.data.size > 0) {
          chunksRef.current.push(event.data)
        }
      }
      recorder.onstop = () => {
        const effectiveMime = recorder.mimeType || mimeType || 'audio/webm'
        const blob = new Blob(chunksRef.current, { type: effectiveMime })
        setRecordedBlob(blob)
        setRecordedMime(effectiveMime)
        setRecordedUrl(URL.createObjectURL(blob))
        chunksRef.current = []
        stopTracks()
      }

      recorderRef.current = recorder
      recorder.start()
      setIsRecording(true)
      setElapsedSeconds(0)

      timerRef.current = window.setInterval(() => {
        setElapsedSeconds((prev) => {
          const next = prev + 1
          if (next >= MAX_RECORDING_SECONDS) {
            stopRecording()
          }
          return next
        })
      }, 1000)
    } catch (err) {
      stopTracks()
      const message =
        err instanceof Error
          ? err.message
          : 'Microphone permission was denied or unavailable.'
      setMicError(message)
    }
  }

  const handleTranscribe = async () => {
    if (!recordedBlob) return
    setIsTranscribing(true)
    setTranscribeError(null)
    try {
      const ext = extensionForMime(recordedMime)
      const result = await transcribeAudio(recordedBlob, `recording.${ext}`, {
        languageCode: languageHint || undefined,
        mode,
      })
      setSttResult(result)
      setCommandText(result.transcript)
      if (result.language_code === 'en-IN' || result.language_code === 'hi-IN') {
        setTtsLanguage(result.language_code)
      }
    } catch (err) {
      setTranscribeError(
        err instanceof Error ? err.message : 'Transcription failed.',
      )
    } finally {
      setIsTranscribing(false)
    }
  }

  const handleUnderstand = async () => {
    const trimmed = commandText.trim()
    if (!trimmed) return
    setIsUnderstanding(true)
    setUnderstandError(null)
    try {
      const result = await understandCommand(trimmed)
      setUnderstanding(result)
      if (result.language === 'en-IN' || result.language === 'hi-IN') {
        setTtsLanguage(result.language)
      }
    } catch (err) {
      setUnderstandError(
        err instanceof Error ? err.message : 'Command understanding failed.',
      )
    } finally {
      setIsUnderstanding(false)
    }
  }

  const handleSynthesize = async () => {
    if (!understanding) return
    const textToSpeak =
      understanding.requires_clarification && understanding.clarification_question
        ? understanding.clarification_question
        : understanding.intent_summary

    setIsSynthesizing(true)
    setTtsError(null)
    try {
      const blob = await synthesizeSpeech(textToSpeak, ttsLanguage)
      setTtsAudioUrl(URL.createObjectURL(blob))
    } catch (err) {
      setTtsError(
        err instanceof Error ? err.message : 'Speech synthesis failed.',
      )
    } finally {
      setIsSynthesizing(false)
    }
  }

  return (
    <div className="space-y-6">
      <div className="rounded-lg border border-indigo-200 bg-indigo-50 px-4 py-3 text-xs text-indigo-900">
        <strong>Privacy Notice:</strong> Recorded audio and entered command text are
        sent through the local backend to <strong>Sarvam AI</strong> for transcription,
        understanding, and speech synthesis. Audio is not stored permanently.
      </div>

      <ol
        aria-label="Voice interaction steps"
        className="flex flex-wrap items-center gap-2 text-xs font-medium text-slate-600"
      >
        <li className="rounded bg-white px-2.5 py-1 shadow-2xs ring-1 ring-slate-200">
          1. Record
        </li>
        <li aria-hidden="true">→</li>
        <li className="rounded bg-white px-2.5 py-1 shadow-2xs ring-1 ring-slate-200">
          2. Transcribe
        </li>
        <li aria-hidden="true">→</li>
        <li className="rounded bg-white px-2.5 py-1 shadow-2xs ring-1 ring-slate-200">
          3. Review
        </li>
        <li aria-hidden="true">→</li>
        <li className="rounded bg-white px-2.5 py-1 shadow-2xs ring-1 ring-slate-200">
          4. Understand
        </li>
        <li aria-hidden="true">→</li>
        <li className="rounded bg-white px-2.5 py-1 shadow-2xs ring-1 ring-slate-200">
          5. Listen
        </li>
      </ol>

      {/* Step 1 & 2: Record & Transcribe */}
      <section className="rounded-lg border border-slate-200 bg-white p-5 shadow-xs">
        <h2 className="text-base font-semibold text-slate-900">
          1. Record &amp; Transcribe (Sarvam Saaras)
        </h2>
        <p className="mt-1 text-xs text-slate-500">
          Speak in Hindi, English, or Hinglish (max {MAX_RECORDING_SECONDS}s).
        </p>

        <div className="mt-4 flex flex-wrap items-center gap-3">
          {!isRecording ? (
            <button
              type="button"
              onClick={() => void startRecording()}
              className="rounded-md bg-indigo-600 px-3.5 py-2 text-xs font-medium text-white hover:bg-indigo-700"
            >
              Start Recording
            </button>
          ) : (
            <button
              type="button"
              onClick={stopRecording}
              className="rounded-md bg-rose-600 px-3.5 py-2 text-xs font-medium text-white hover:bg-rose-700"
            >
              Stop Recording ({elapsedSeconds}s / {MAX_RECORDING_SECONDS}s)
            </button>
          )}

          <label className="flex items-center gap-1.5 text-xs text-slate-600">
            Mode:
            <select
              value={mode}
              onChange={(e) => setMode(e.target.value as TranscriptionMode)}
              className="rounded border border-slate-300 bg-white px-2 py-1 text-xs"
            >
              <option value="codemix">Code-mix (Hinglish)</option>
              <option value="transcribe">Transcribe</option>
              <option value="translate">Translate to English</option>
            </select>
          </label>

          <label className="flex items-center gap-1.5 text-xs text-slate-600">
            Language:
            <select
              value={languageHint}
              onChange={(e) => setLanguageHint(e.target.value)}
              className="rounded border border-slate-300 bg-white px-2 py-1 text-xs"
            >
              <option value="">Auto-detect</option>
              <option value="hi-IN">Hindi (hi-IN)</option>
              <option value="en-IN">English (en-IN)</option>
            </select>
          </label>
        </div>

        {micError && (
          <p role="alert" className="mt-3 text-xs text-rose-700">
            {micError}
          </p>
        )}

        {recordedUrl && (
          <div className="mt-4 flex flex-wrap items-center gap-3 rounded-md bg-slate-50 p-3">
            <audio controls src={recordedUrl} className="h-9" />
            <button
              type="button"
              disabled={isTranscribing}
              onClick={() => void handleTranscribe()}
              className="rounded-md bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-50"
            >
              {isTranscribing ? 'Transcribing...' : 'Transcribe Recording'}
            </button>
            <button
              type="button"
              onClick={discardRecording}
              className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100"
            >
              Discard
            </button>
          </div>
        )}

        {transcribeError && (
          <p role="alert" className="mt-3 text-xs text-rose-700">
            {transcribeError}
          </p>
        )}

        {sttResult && (
          <div className="mt-3 flex flex-wrap items-center gap-3 text-xs text-slate-600">
            <span>
              Model: <code>{sttResult.model}</code>
            </span>
            {sttResult.language_code && (
              <span>
                Detected language: <code>{sttResult.language_code}</code>
              </span>
            )}
          </div>
        )}
      </section>

      {/* Step 3 & 4: Review & Understand */}
      <section className="rounded-lg border border-slate-200 bg-white p-5 shadow-xs">
        <h2 className="text-base font-semibold text-slate-900">
          2. Review &amp; Understand (Sarvam LLM)
        </h2>
        <p className="mt-1 text-xs text-slate-500">
          Edit the transcription or type a command directly (no microphone required).
        </p>

        <textarea
          rows={3}
          value={commandText}
          onChange={(e) => setCommandText(e.target.value)}
          placeholder="e.g., Har Monday subah 10 baje GitHub issues check karna"
          className="mt-3 w-full rounded-md border border-slate-300 p-2.5 text-sm text-slate-900 focus:border-indigo-500 focus:outline-none"
        />

        <div className="mt-3 flex items-center gap-3">
          <button
            type="button"
            disabled={isUnderstanding || !commandText.trim()}
            onClick={() => void handleUnderstand()}
            className="rounded-md bg-indigo-600 px-3.5 py-2 text-xs font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
          >
            {isUnderstanding ? 'Analyzing...' : 'Understand Command'}
          </button>
        </div>

        {understandError && (
          <p role="alert" className="mt-3 text-xs text-rose-700">
            {understandError}
          </p>
        )}

        {understanding && (
          <div className="mt-4 space-y-2 rounded-md border border-slate-200 bg-slate-50 p-4 text-sm">
            <div>
              <span className="text-xs font-semibold uppercase text-slate-500">
                Intent Summary
              </span>
              <p className="font-medium text-slate-900">
                {understanding.intent_summary}
              </p>
            </div>
            <div className="flex flex-wrap gap-4 text-xs text-slate-600">
              <span>
                Language: <code>{understanding.language}</code>
              </span>
              <span>
                Clarification needed:{' '}
                <strong>{understanding.requires_clarification ? 'Yes' : 'No'}</strong>
              </span>
            </div>
            <div>
              <span className="text-xs font-semibold uppercase text-slate-500">
                Task Description
              </span>
              <p className="text-slate-700">{understanding.task_description}</p>
            </div>
            {understanding.requires_clarification &&
              understanding.clarification_question && (
                <div className="rounded border border-amber-200 bg-amber-50 p-2.5 text-xs text-amber-900">
                  <strong>Clarification:</strong>{' '}
                  {understanding.clarification_question}
                </div>
              )}
          </div>
        )}
      </section>

      {/* Step 5: Listen */}
      <section className="rounded-lg border border-slate-200 bg-white p-5 shadow-xs">
        <h2 className="text-base font-semibold text-slate-900">
          3. Voice Feedback (Sarvam Bulbul TTS)
        </h2>
        <p className="mt-1 text-xs text-slate-500">
          Synthesize the intent summary or clarification question into audio.
        </p>

        <div className="mt-3 flex flex-wrap items-center gap-3">
          <label className="flex items-center gap-1.5 text-xs text-slate-600">
            Voice Language:
            <select
              value={ttsLanguage}
              onChange={(e) => setTtsLanguage(e.target.value)}
              className="rounded border border-slate-300 bg-white px-2 py-1 text-xs"
            >
              <option value="hi-IN">Hindi (hi-IN)</option>
              <option value="en-IN">English (en-IN)</option>
            </select>
          </label>
          <button
            type="button"
            disabled={!understanding || isSynthesizing}
            onClick={() => void handleSynthesize()}
            className="rounded-md bg-slate-900 px-3.5 py-2 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-50"
          >
            {isSynthesizing ? 'Synthesizing...' : 'Listen to Response'}
          </button>
        </div>

        {ttsError && (
          <p role="alert" className="mt-3 text-xs text-rose-700">
            {ttsError}
          </p>
        )}

        {ttsAudioUrl && (
          <div className="mt-3">
            <audio controls autoPlay src={ttsAudioUrl} className="h-9 w-full max-w-md" />
          </div>
        )}
      </section>
    </div>
  )
}
