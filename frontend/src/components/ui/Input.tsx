import { useId } from 'react'
import type { InputHTMLAttributes } from 'react'

type InputProps = InputHTMLAttributes<HTMLInputElement> & {
  error?: string
  hint?: string
  label: string
}

export function Input({ error, hint, id, label, ...props }: InputProps) {
  const generatedId = useId()
  const inputId = id ?? generatedId
  const hintId = `${inputId}-hint`
  const errorId = `${inputId}-error`
  const describedBy = [hint ? hintId : null, error ? errorId : null].filter(Boolean).join(' ')

  return (
    <div className="grid gap-1.5">
      <label className="font-semibold text-ink" htmlFor={inputId}>
        {label}
      </label>
      <input
        {...props}
        aria-describedby={describedBy || undefined}
        aria-invalid={error ? true : undefined}
        className={`min-h-10 rounded-(--radius-sm) border bg-surface px-3 text-text placeholder:text-muted disabled:cursor-not-allowed disabled:bg-(--canvas) ${error ? 'border-danger' : 'border-line'} ${props.className ?? ''}`}
        id={inputId}
      />
      {hint && (
        <p className="text-xs text-muted" id={hintId}>
          {hint}
        </p>
      )}
      {error && (
        <p className="text-sm text-danger" id={errorId}>
          {error}
        </p>
      )}
    </div>
  )
}
