import { Bot, DatabaseZap, FlaskConical, LayoutDashboard, MessageSquareText } from 'lucide-react'
import { NavLink } from 'react-router-dom'

const navItems = [
  { to: '/assistant', label: '智能助手', icon: Bot },
  { to: '/knowledge', label: '知识库', icon: LayoutDashboard },
  { to: '/chat', label: 'RAG 调试', icon: MessageSquareText },
  { to: '/eval', label: '评估', icon: FlaskConical },
]

export default function SidebarNav() {
  return (
    <aside className="flex h-full flex-col rounded-[32px] border border-white/10 bg-[#0a111d]/90 p-5 shadow-[0_24px_100px_rgba(2,8,20,0.55)]">
      <div className="mb-8 flex items-center gap-3">
        <div className="flex h-11 w-11 items-center justify-center rounded-2xl border border-cyan-300/20 bg-cyan-300/10">
          <DatabaseZap className="h-5 w-5 text-cyan-200" />
        </div>
        <div>
          <div className="text-[11px] uppercase tracking-[0.28em] text-cyan-200/60">Local RAG</div>
          <div className="text-base font-semibold text-white">知识库工作台</div>
        </div>
      </div>

      <nav className="flex flex-1 flex-col gap-2">
        {navItems.map((item) => {
          const Icon = item.icon
          return (
            <NavLink
              key={item.to}
              to={item.to}
              className={({ isActive }) =>
                `flex items-center gap-3 rounded-2xl px-4 py-3 text-sm transition ${
                  isActive
                    ? 'border border-cyan-300/20 bg-cyan-300/10 text-white shadow-[inset_0_1px_0_rgba(255,255,255,0.08)]'
                    : 'text-slate-300 hover:bg-white/[0.04] hover:text-white'
                }`
              }
            >
              <Icon className="h-4 w-4" />
              <span>{item.label}</span>
            </NavLink>
          )
        })}
      </nav>

      <div className="rounded-3xl border border-white/10 bg-white/[0.03] p-4 text-sm text-slate-300">
        <div className="mb-2 text-[11px] uppercase tracking-[0.24em] text-cyan-200/60">工作流</div>
        <p className="leading-6">
          使用“智能助手”进行统一对话，“RAG 调试”页继续查看检索细节，最后到评估页回看命中情况。
        </p>
      </div>
    </aside>
  )
}
