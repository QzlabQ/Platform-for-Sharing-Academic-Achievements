import { Link, useLocation } from 'react-router'
import type { ReactNode } from 'react'

export function PublicLayout({ children }: { children: ReactNode }) {
  const location = useLocation()
  const onSearchPage = location.pathname === '/'

  return (
    <>
      <header className="border-b border-line bg-surface">
        <div className="shell flex h-[var(--header-h)] items-center gap-12">
          <Link
            aria-label="ScholarFlow 首页"
            className="flex items-center gap-2 text-[22px] font-bold tracking-tight text-ink"
            to="/"
          >
            <svg aria-hidden="true" width="36" height="36" viewBox="0 0 36 36" fill="none">
              <path d="M2 9 18 2 34 9 18 16Z" fill="#2358d8" />
              <path
                d="M2 15 18 22 34 15M2 22 18 29 34 22"
                stroke="#2358d8"
                strokeWidth="4"
                strokeLinejoin="round"
              />
            </svg>
            <span aria-hidden="true">ScholarFlow</span>
          </Link>
          <nav aria-label="公开页面" className="flex h-full">
            <Link
              aria-current={onSearchPage ? 'page' : undefined}
              className={`grid place-items-center border-b-3 px-2 ${onSearchPage ? 'border-primary font-bold text-primary' : 'border-transparent text-text hover:text-primary'}`}
              to="/"
            >
              成果检索
            </Link>
          </nav>
          <span className="ml-auto text-muted">学术成果共享平台</span>
        </div>
      </header>
      {children}
    </>
  )
}
