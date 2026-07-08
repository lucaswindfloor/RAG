import type { PropsWithChildren } from 'react'

import SidebarNav from '@/components/SidebarNav'
import { useWorkbenchStore } from '@/store/workbench'

export default function WorkbenchShell({ children }: PropsWithChildren) {
  const error = useWorkbenchStore((state) => state.error)
  const isBusy = useWorkbenchStore((state) => state.isBusy)

  return (
    <div className="min-h-screen bg-[#050b14] text-slate-100">
      <div className="pointer-events-none fixed inset-0 bg-[radial-gradient(circle_at_top_left,rgba(34,211,238,0.18),transparent_28%),radial-gradient(circle_at_bottom_right,rgba(251,146,60,0.14),transparent_25%)]" />
      <div className="relative mx-auto grid min-h-screen max-w-[1680px] grid-cols-[280px_minmax(0,1fr)] gap-6 px-6 py-6">
        <SidebarNav />
        <main className="flex min-h-[calc(100vh-3rem)] flex-col gap-5 overflow-hidden rounded-[34px] border border-white/10 bg-[#0b1220]/85 p-6 shadow-[0_32px_120px_rgba(0,0,0,0.45)]">
          <header className="flex items-center justify-between border-b border-white/10 pb-5">
            <div>
              <div className="mb-2 text-[11px] uppercase tracking-[0.28em] text-cyan-200/60">Desktop-first Workbench</div>
              <h1 className="text-3xl font-semibold tracking-[0.01em] text-white">文件优先的本地 RAG 交互层</h1>
            </div>
            <div className="flex items-center gap-3">
              <div className="rounded-full border border-white/10 px-4 py-2 text-xs text-slate-300">
                {isBusy ? '正在执行任务' : '系统待命'}
              </div>
              {error ? (
                <div className="max-w-[360px] rounded-full border border-amber-300/20 bg-amber-400/10 px-4 py-2 text-xs text-amber-100">
                  {error}
                </div>
              ) : null}
            </div>
          </header>
          <div className="flex-1 overflow-auto">{children}</div>
        </main>
      </div>
    </div>
  )
}
