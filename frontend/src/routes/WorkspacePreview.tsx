import { useState } from 'react'
import { useLocation } from 'react-router'
import { AdminLayout, ResearcherLayout } from '@/components/layouts/WorkspaceLayout'
import {
  Button,
  Card,
  ConfirmDialog,
  DataTable,
  Input,
  Pagination,
  StatusBadge,
} from '@/components/ui'

const pages: Record<string, { title: string; description: string; status: string }> = {
  '/researcher': {
    title: '个人门户',
    description: '管理本人门户的公开资料和展示设置。',
    status: '门户已连接',
  },
  '/researcher/works': {
    title: '成果展示',
    description: '检查已选成果的展示状态，并调整本人门户中的排列。',
    status: '展示设置已保存',
  },
  '/researcher/claims': {
    title: '认领进度',
    description: '查看申请编号、当前状态和下一步办理提示。',
    status: '等待核验',
  },
  '/researcher/account': {
    title: '账号安全',
    description: '维护个人资料并检查当前账号安全设置。',
    status: '账号正常',
  },
  '/admin': {
    title: '管理工作台',
    description: '汇总待办理任务和服务运行状态。',
    status: '服务正常',
  },
  '/admin/tasks': {
    title: '采集任务',
    description: '查看任务队列、执行状态与最近一次进度。',
    status: '待运行',
  },
  '/admin/review': {
    title: '成果审核',
    description: '核对成果当前版本和审核状态。',
    status: '待审核',
  },
  '/admin/accounts': {
    title: '账号管理',
    description: '按账号标识查看状态和角色信息。',
    status: '账号已核验',
  },
}

export function WorkspacePreview() {
  const { pathname } = useLocation()
  const page = pages[pathname]
  const isAdmin = pathname.startsWith('/admin')
  const [pageNumber, setPageNumber] = useState(1)
  const [dialogOpen, setDialogOpen] = useState(false)
  const [query, setQuery] = useState('')
  if (!page) return null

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
        <div className="mb-5 grid max-w-lg gap-4 sm:grid-cols-[1fr_auto] sm:items-end">
          <Input
            label="按编号或名称筛选"
            onChange={(event) => setQuery(event.currentTarget.value)}
            placeholder="例如 SF-2026-001"
            value={query}
          />
          <Button onClick={() => setQuery(query.trim())} variant="secondary">
            应用筛选
          </Button>
        </div>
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
          rows={[
            { id: 'SF-2026-001', name: '学术成果共享平台', status: '资料齐全' },
            { id: 'SF-2026-002', name: '科研合作网络分析', status: '需要复核' },
          ].filter((row) => `${row.id} ${row.name}`.toLowerCase().includes(query.toLowerCase()))}
        />
        <div className="mt-5">
          <Pagination onPageChange={setPageNumber} page={pageNumber} pageCount={3} />
        </div>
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

  return isAdmin ? (
    <AdminLayout title={page.title}>{content}</AdminLayout>
  ) : (
    <ResearcherLayout title={page.title}>{content}</ResearcherLayout>
  )
}
