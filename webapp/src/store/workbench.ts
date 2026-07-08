import { create } from 'zustand'

import type {
  AskResult,
  ChatMessage,
  EvalRow,
  EvalSummary,
  IngestSummary,
  KnowledgeFileItem,
} from '@/utils/api'

interface ChatTurn {
  id: string
  user: ChatMessage
  assistant?: AskResult
}

interface WorkbenchState {
  files: KnowledgeFileItem[]
  ingestSummary: IngestSummary | null
  askResult: AskResult | null
  activeSessionId: string
  chatMessages: ChatMessage[]
  chatTurns: ChatTurn[]
  evalSummary: EvalSummary | null
  evalRows: EvalRow[]
  isBusy: boolean
  error: string
  setFiles: (files: KnowledgeFileItem[]) => void
  setIngestSummary: (summary: IngestSummary | null) => void
  setAskResult: (result: AskResult | null) => void
  addChatTurn: (question: string, result: AskResult) => void
  clearChat: () => void
  setEvalResult: (summary: EvalSummary | null, rows: EvalRow[]) => void
  setBusy: (busy: boolean) => void
  setError: (error: string) => void
}

export const useWorkbenchStore = create<WorkbenchState>((set) => ({
  files: [],
  ingestSummary: null,
  askResult: null,
  activeSessionId: '',
  chatMessages: [],
  chatTurns: [],
  evalSummary: null,
  evalRows: [],
  isBusy: false,
  error: '',
  setFiles: (files) => set({ files }),
  setIngestSummary: (ingestSummary) => set({ ingestSummary }),
  setAskResult: (askResult) => set({ askResult }),
  addChatTurn: (question, result) =>
    set((state) => {
      const userMessage: ChatMessage = { role: 'user', content: question }
      const assistantMessage: ChatMessage = { role: 'assistant', content: result.answer }
      return {
        askResult: result,
        activeSessionId: result.session?.session_id || state.activeSessionId,
        chatMessages: [...state.chatMessages, userMessage, assistantMessage],
        chatTurns: [
          ...state.chatTurns,
          {
            id: `${Date.now()}-${state.chatTurns.length}`,
            user: userMessage,
            assistant: result,
          },
        ],
      }
    }),
  clearChat: () => set({ askResult: null, activeSessionId: '', chatMessages: [], chatTurns: [] }),
  setEvalResult: (evalSummary, evalRows) => set({ evalSummary, evalRows }),
  setBusy: (isBusy) => set({ isBusy }),
  setError: (error) => set({ error }),
}))
