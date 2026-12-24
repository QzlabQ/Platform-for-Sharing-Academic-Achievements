import { useLayoutEffect, useId, useRef } from 'react'
import type { KeyboardEvent } from 'react'
import { Button } from './Button'

type ConfirmDialogProps = {
  cancelLabel?: string
  confirmLabel: string
  description: string
  onCancel: () => void
  onConfirm: () => void
  open: boolean
  title: string
}

export function ConfirmDialog({
  cancelLabel = '取消',
  confirmLabel,
  description,
  onCancel,
  onConfirm,
  open,
  title,
}: ConfirmDialogProps) {
  const titleId = useId()
  const descriptionId = useId()
  const dialogRef = useRef<HTMLDialogElement>(null)
  const cancelRef = useRef<HTMLButtonElement>(null)

  useLayoutEffect(() => {
    const dialog = dialogRef.current
    if (!open || !dialog) return

    const previousFocus =
      document.activeElement instanceof HTMLElement ? document.activeElement : null
    dialog.showModal()
    cancelRef.current?.focus()

    return () => {
      dialog.close()
      previousFocus?.focus()
    }
  }, [open])

  if (!open) return null

  function handleKeyDown(event: KeyboardEvent<HTMLDialogElement>) {
    if (event.key === 'Escape') {
      event.preventDefault()
      onCancel()
      return
    }

    if (event.key !== 'Tab') return
    const buttons = event.currentTarget.querySelectorAll<HTMLButtonElement>('button:enabled')
    const first = buttons[0]
    const last = buttons[buttons.length - 1]
    const boundary = event.shiftKey ? first : last
    if (document.activeElement === boundary || document.activeElement === event.currentTarget) {
      event.preventDefault()
      const next = event.shiftKey ? last : first
      next?.focus()
    }
  }

  return (
    <dialog
      ref={dialogRef}
      role="alertdialog"
      aria-labelledby={titleId}
      aria-describedby={descriptionId}
      className="m-auto w-[min(32rem,100%-3rem)] rounded-(--radius) border border-line bg-surface p-6 text-text shadow-xl backdrop:bg-ink/45"
      onKeyDown={handleKeyDown}
      onCancel={(event) => {
        event.preventDefault()
        onCancel()
      }}
      onMouseDown={(event) => {
        // 点击遮罩时保留对话框内的当前焦点。
        if (event.target === event.currentTarget) event.preventDefault()
      }}
    >
      <div className="flex items-center justify-between">
        <h2 className="text-xl font-bold text-ink" id={titleId}>
          {title}
        </h2>
        <button
          type="button"
          className="size-9 rounded-lg text-2xl text-muted hover:bg-(--canvas)"
          aria-label="关闭"
          onClick={onCancel}
        >
          ×
        </button>
      </div>
      <p className="mt-3" id={descriptionId}>
        {description}
      </p>
      <div className="mt-6 flex justify-end gap-3">
        <Button onClick={onCancel} ref={cancelRef} variant="secondary">
          {cancelLabel}
        </Button>
        <Button onClick={onConfirm} variant="danger">
          {confirmLabel}
        </Button>
      </div>
    </dialog>
  )
}
