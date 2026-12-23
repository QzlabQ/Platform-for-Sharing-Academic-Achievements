import type { ReactNode } from 'react'

export type DataColumn<Row> = {
  key: string
  header: string
  render: (row: Row) => ReactNode
}

type DataTableProps<Row> = {
  columns: DataColumn<Row>[]
  emptyMessage?: string
  rows: Row[]
  rowKey: (row: Row) => string
  label: string
}

export function DataTable<Row>({
  columns,
  emptyMessage = '暂无记录',
  label,
  rowKey,
  rows,
}: DataTableProps<Row>) {
  return (
    <div className="overflow-x-auto rounded-(--radius-sm) border border-line">
      <table className="w-full border-collapse text-left" aria-label={label}>
        <thead className="bg-(--primary-soft) text-ink">
          <tr>
            {columns.map((column) => (
              <th className="px-4 py-3 font-bold" key={column.key} scope="col">
                {column.header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.length ? (
            rows.map((row) => (
              <tr
                className="border-t border-line odd:bg-surface even:bg-(--canvas)"
                key={rowKey(row)}
              >
                {columns.map((column) => (
                  <td className="px-4 py-3" key={column.key}>
                    {column.render(row)}
                  </td>
                ))}
              </tr>
            ))
          ) : (
            <tr>
              <td
                className="px-4 py-8 text-center text-muted"
                colSpan={Math.max(columns.length, 1)}
              >
                {emptyMessage}
              </td>
            </tr>
          )}
        </tbody>
      </table>
    </div>
  )
}
