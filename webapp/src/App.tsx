import { BrowserRouter as Router, Navigate, Route, Routes } from 'react-router-dom'

import AssistantPage from '@/pages/AssistantPage'
import WorkbenchShell from '@/components/WorkbenchShell'
import ChatPage from '@/pages/ChatPage'
import EvalPage from '@/pages/EvalPage'
import KnowledgePage from '@/pages/KnowledgePage'

export default function App() {
  return (
    <Router>
      <WorkbenchShell>
        <Routes>
          <Route path="/" element={<Navigate to="/assistant" replace />} />
          <Route path="/assistant" element={<AssistantPage />} />
          <Route path="/knowledge" element={<KnowledgePage />} />
          <Route path="/chat" element={<ChatPage />} />
          <Route path="/eval" element={<EvalPage />} />
        </Routes>
      </WorkbenchShell>
    </Router>
  )
}
