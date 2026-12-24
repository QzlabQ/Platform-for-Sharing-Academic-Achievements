import { useState } from 'react'
import { AdminLayout, ResearcherLayout } from '@/layouts/WorkspaceLayout'
import {
  Button,
  Card,
  ConfirmDialog,
  DataTable,
  Input,
  ErrorState,
  LoadingState,
  Pagination,
  StatusBadge,
} from '@/components/ui'

import type { WorkspacePage } from './workspacePages'

const records = [
  { id: 'SF-2026-001', name: '学术成果共享平台', status: '资料齐全' },
  { id: 'SF-2026-002', name: '科研合作网络分析', status: '需要复核' },
  { id: 'SF-2026-003', name: '开放学术数据目录', status: '资料齐全' },
  { id: 'SF-2026-004', name: '跨学科作者关系图谱', status: '需要复核' },
  { id: 'SF-2026-005', name: '文献关联检索方法', status: '资料齐全' },
]
const pageSize = 3

export function WorkspacePreview({ page }: { page: WorkspacePage }) {
  const [pageNumber, setPageNumber] = useState(1)
  const [dialogOpen, setDialogOpen] = useState(false)
  const [query, setQuery] = useState('')
  const [filter, setFilter] = useState('')
  const [preview, setPreview] = useState<'records' | 'loading' | 'error'>('records')
  const matches = records.filter((row) => (row.id + ' ' + row.name).toLowerCase().includes(filter))
  const start = (pageNumber - 1) * pageSize

  const content = (
    <div className="grid gap-6">
      <div>
        <p className="mt-2 max-w-3xl text-muted">{page.description}</p>
      </div>
      <Card title="当前状态">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <StatusBadge label={page.status} tone="info" />
            <span className="text-sm text-muted">示例数据 · 不会提交到服务端</span>
          </div>
          <Button onClick={() => setDialogOpen(true)} variant="danger">
            预览确认操作
          </Button>
        </div>
      </Card>
      <Card title="记录与筛选">
        <form
          className="mb-5 flex items-end gap-4"
          onSubmit={(event) => {
            event.preventDefault()
            setFilter(query.trim().toLowerCase())
            setPageNumber(1)
            setPreview('records')
          }}
        >
          <Input
            label="按编号或名称筛选"
            onChange={(event) => setQuery(event.currentTarget.value)}
            placeholder="例如 SF-2026-001"
            value={query}
          />
          <Button type="submit">应用筛选</Button>
          <div className="ml-auto flex gap-2">
            <Button
              variant="secondary"
              aria-pressed={preview === 'loading'}
              onClick={() => setPreview(preview === 'loading' ? 'records' : 'loading')}
            >
              {preview === 'loading' ? '返回列表' : '预览加载'}
            </Button>
            <Button variant="secondary" onClick={() => setPreview('error')}>
              预览错误
            </Button>
          </div>
        </form>
        {preview === 'loading' ? (
          <LoadingState label="正在读取示例记录" />
        ) : preview === 'error' ? (
          <ErrorState message="示例服务暂不可用" onRetry={() => setPreview('records')} />
        ) : (
          <>
            <DataTable
              columns={[
                { key: 'id', header: '编号', render: (row) => row.id },
                { key: 'name', header: '名称', render: (row) => row.name },
                {
                  key: 'status',
                  header: '状态',
                  render: (row) => <StatusBadge label={row.status} tone="neutral" />,
                },
              ]}
              emptyMessage="当前条件下没有记录。"
              label={`${page.title}示例记录`}
              rowKey={(row) => row.id}
              rows={matches.slice(start, start + pageSize)}
            />
            {matches.length > 0 && (
              <div className="mt-5">
                <Pagination
                  onPageChange={setPageNumber}
                  page={pageNumber}
                  pageCount={Math.ceil(matches.length / pageSize)}
                />
              </div>
            )}
          </>
        )}
      </Card>
      <ConfirmDialog
        confirmLabel="继续预览"
        description="这是通用确认窗口的示例，不会修改任何业务数据。"
        onCancel={() => setDialogOpen(false)}
        onConfirm={() => setDialogOpen(false)}
        open={dialogOpen}
        title="确认预览操作"
      />
    </div>
  )

  return page.kind === 'admin' ? (
    <AdminLayout title={page.title}>{content}</AdminLayout>
  ) : (
    <ResearcherLayout title={page.title}>{content}</ResearcherLayout>
  )
}
