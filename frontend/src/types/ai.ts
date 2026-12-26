export type TranscriptionMode =
  | 'codemix'
  | 'transcribe'
  | 'translate'
  | 'verbatim'
  | 'translit'

export interface TranscribeResponse {
  transcript: string
  language_code: string | null
  model: string
  request_id: string | null
}

export interface CommandUnderstanding {
  intent_summary: string
  language: string
  task_description: string
  requires_clarification: boolean
  clarification_question: string | null
}
