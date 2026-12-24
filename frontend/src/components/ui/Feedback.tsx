import { Button } from './Button'

export function LoadingState({ label = '正在加载' }: { label?: string }) {
  return (
    <p
      aria-live="polite"
      className="flex items-center justify-center gap-2 py-8 text-muted"
      role="status"
    >
      <span
        aria-hidden="true"
        className="size-4 animate-spin rounded-full border-2 border-primary border-r-transparent motion-reduce:animate-none"
      />
      {label}
    </p>
  )
}

export function ErrorState({
  message,
  onRetry,
  retryLabel = '重试',
}: {
  message: string
  onRetry?: () => void
  retryLabel?: string
}) {
  return (
    <div className="grid justify-items-center gap-3 rounded-(--radius-sm) border border-red-200 bg-red-50 p-6 text-center">
      <p className="text-danger" role="alert">
        {message}
      </p>
      {onRetry && (
        <Button onClick={onRetry} variant="danger">
          {retryLabel}
        </Button>
      )}
    </div>
  )
}
