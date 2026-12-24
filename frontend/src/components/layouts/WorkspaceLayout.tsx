import { Link, useLocation } from 'react-router'
import type { ReactNode } from 'react'

export type LayoutNavigationItem = {
  label: string
  to: string
}

type WorkspaceLayoutProps = {
  children: ReactNode
  items: LayoutNavigationItem[]
  kind: 'researcher' | 'admin'
  title: string
}

export function WorkspaceLayout({ children, items, kind, title }: WorkspaceLayoutProps) {
  const { pathname } = useLocation()
  const workspaceName = kind === 'admin' ? '管理工作区' : '个人工作区'

  return (
    <div className="min-h-screen bg-(--canvas)">
      <aside
        aria-label={workspaceName}
        className="fixed inset-y-0 left-0 flex w-60 flex-col bg-ink px-4 py-6 text-white"
      >
        <Link className="mb-8 px-3 text-xl font-bold" to="/">
          ScholarFlow
        </Link>
        <nav aria-label={`${workspaceName}导航`} className="grid gap-1">
          {items.map((item) => (
            <Link
              aria-current={pathname === item.to ? 'page' : undefined}
              className={`rounded-(--radius-sm) px-3 py-2 text-sm hover:bg-white/10 hover:text-white ${pathname === item.to ? 'bg-white/15 font-semibold text-white' : 'text-white/85'}`}
              key={item.to}
              to={item.to}
            >
              {item.label}
            </Link>
          ))}
        </nav>
      </aside>
      <div className="ml-60 min-h-screen">
        <header className="flex h-[var(--header-h)] items-center justify-between border-b border-line bg-surface px-8">
          <h1 className="text-lg font-bold text-ink">{title}</h1>
          <Link className="text-sm font-semibold text-primary hover:underline" to="/">
            返回前台
          </Link>
        </header>
        <main className="p-8">{children}</main>
      </div>
    </div>
  )
}

export function ResearcherLayout({
  children,
  title = '个人工作区',
}: {
  children: ReactNode
  title?: string
}) {
  return (
    <WorkspaceLayout
      items={[
        { label: '个人门户', to: '/researcher' },
        { label: '成果展示', to: '/researcher/works' },
        { label: '认领进度', to: '/researcher/claims' },
        { label: '账号安全', to: '/researcher/account' },
      ]}
      kind="researcher"
      title={title}
    >
      {children}
    </WorkspaceLayout>
  )
}

export function AdminLayout({
  children,
  title = '管理工作区',
}: {
  children: ReactNode
  title?: string
}) {
  return (
    <WorkspaceLayout
      items={[
        { label: '工作台', to: '/admin' },
        { label: '采集任务', to: '/admin/tasks' },
        { label: '成果审核', to: '/admin/review' },
        { label: '账号管理', to: '/admin/accounts' },
      ]}
      kind="admin"
      title={title}
    >
      {children}
    </WorkspaceLayout>
  )
}
