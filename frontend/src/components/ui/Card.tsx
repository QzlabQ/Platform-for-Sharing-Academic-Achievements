import { useId } from 'react'
import type { HTMLAttributes, ReactNode } from 'react'

type CardProps = HTMLAttributes<HTMLElement> & {
  children: ReactNode
  title?: string
}

export function Card({ children, className = '', title, ...props }: CardProps) {
  const titleId = useId()
  return (
    <section
      {...props}
      aria-labelledby={title ? titleId : props['aria-labelledby']}
      className={`rounded-(--radius) border border-line bg-surface shadow-sm ${className}`}
    >
      {title && (
        <h2 className="border-b border-line px-5 py-4 text-lg font-bold text-ink" id={titleId}>
          {title}
        </h2>
      )}
      <div className="p-5">{children}</div>
    </section>
  )
}
