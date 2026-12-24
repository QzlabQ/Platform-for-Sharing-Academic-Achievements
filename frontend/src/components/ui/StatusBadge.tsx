import type { HTMLAttributes } from 'react'

type StatusBadgeProps = HTMLAttributes<HTMLSpanElement> & {
  label: string
  tone: 'success' | 'warning' | 'danger' | 'neutral' | 'info'
}

const tones = {
  success: 'bg-green-50 text-success',
  warning: 'bg-amber-50 text-warning',
  danger: 'bg-red-50 text-danger',
  neutral: 'bg-(--canvas) text-muted',
  info: 'bg-(--primary-soft) text-primary',
}

export function StatusBadge({ className = '', label, tone, ...props }: StatusBadgeProps) {
  return (
    <span
      {...props}
      className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-semibold ${tones[tone]} ${className}`}
      role="status"
    >
      <span aria-hidden="true" className="size-1.5 rounded-full bg-current" />
      {label}
    </span>
  )
}
