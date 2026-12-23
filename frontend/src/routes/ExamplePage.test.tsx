import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, expect, it } from 'vitest'
import { AppRoutes } from './AppRoutes'

afterEach(cleanup)

function openPage(path = '/') {
  render(
    <MemoryRouter initialEntries={[path]}>
      <AppRoutes />
    </MemoryRouter>,
  )
}

it('按作者检索后可以继续筛选成果类型', () => {
  openPage()
  expect(screen.getAllByRole('article')).toHaveLength(4)
  fireEvent.change(screen.getByRole('searchbox'), { target: { value: ' 陈之远 ' } })
  fireEvent.click(screen.getByRole('button', { name: '检索' }))
  expect(screen.getAllByRole('article')).toHaveLength(2)
  fireEvent.click(screen.getByRole('button', { name: /专利/ }))
  expect(screen.getAllByRole('article')).toHaveLength(1)
  expect(screen.getByRole('article').textContent).toContain('文献关联')
  fireEvent.click(screen.getByRole('button', { name: /全部类型/ }))
  expect(screen.getAllByRole('article')).toHaveLength(2)
})

it('从地址恢复题名和类型，结果为空时可以清除条件', () => {
  openPage('/?q=图谱&kind=专著')
  expect(screen.getByDisplayValue('图谱')).toBeTruthy()
  expect(screen.getByText(/没有符合条件的成果/)).toBeTruthy()
  fireEvent.click(screen.getByRole('link', { name: '清除条件' }))
  expect(screen.getAllByRole('article')).toHaveLength(4)
  expect(screen.getByDisplayValue('')).toBeTruthy()
})

it('从未知地址可以返回检索页', () => {
  openPage('/missing')
  fireEvent.click(screen.getByRole('link', { name: '返回成果检索' }))
  expect(screen.getByRole('search')).toBeTruthy()
})
