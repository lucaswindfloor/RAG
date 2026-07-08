import type { PropsWithChildren, ReactNode } from 'react'

interface PanelCardProps extends PropsWithChildren {
  title: string
  eyebrow?: string
  action?: ReactNode
  className?: string
}

export default function PanelCard({
  title,
  eyebrow,
  action,
  className = '',
  children,
}: PanelCardProps) {
  return (
    <section
      className={`rounded-[28px] border border-white/10 bg-white/[0.04] p-6 shadow-[0_20px_80px_rgba(0,0,0,0.35)] backdrop-blur-xl ${className}`}
    >
      <div className="mb-5 flex items-start justify-between gap-4">
        <div>
          {eyebrow ? (
            <div className="mb-2 text-[11px] uppercase tracking-[0.28em] text-cyan-200/65">
              {eyebrow}
            </div>
          ) : null}
          <h2 className="text-lg font-semibold tracking-[0.02em] text-white">{title}</h2>
        </div>
        {action}
      </div>
      {children}
    </section>
  )
}
