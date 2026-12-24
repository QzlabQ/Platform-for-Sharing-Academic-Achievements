import { Button } from './Button'

type PaginationProps = {
  page: number
  pageCount: number
  onPageChange: (page: number) => void
}

export function Pagination({ page, pageCount, onPageChange }: PaginationProps) {
  const safePageCount = Math.max(1, pageCount)
  const safePage = Math.min(Math.max(1, page), safePageCount)

  return (
    <nav aria-label="分页" className="flex items-center justify-center gap-4">
      <Button
        disabled={safePage <= 1}
        onClick={() => onPageChange(safePage - 1)}
        variant="secondary"
      >
        上一页
      </Button>
      <span aria-live="polite" className="min-w-24 text-center text-sm text-muted">
        第 {safePage} 页，共 {safePageCount} 页
      </span>
      <Button
        disabled={safePage >= safePageCount}
        onClick={() => onPageChange(safePage + 1)}
        variant="secondary"
      >
        下一页
      </Button>
    </nav>
  )
}
