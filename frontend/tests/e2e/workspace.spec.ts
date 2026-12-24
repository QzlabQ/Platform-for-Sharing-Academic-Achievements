import { expect, test } from '@playwright/test'

test.use({ viewport: { width: 1080, height: 720 } })

test('检索首页可以进入工作区，切换栏目不继承筛选和页码', async ({ page, baseURL }) => {
  await page.goto(new URL('/?kind=论文', baseURL ?? 'http://127.0.0.1:5173').href)
  await expect(page.getByRole('article')).toHaveCount(2)
  await page.getByRole('link', { name: '管理工作区预览' }).click()
  await page.getByRole('link', { name: '采集任务' }).click()
  const filter = page.getByRole('textbox', { name: '按编号或名称筛选' })
  await filter.fill('SF-2026')
  await filter.press('Enter')
  await page.getByRole('button', { name: '下一页' }).click()
  await expect(page.getByText('SF-2026-004')).toBeVisible()
  await page.getByRole('link', { name: '账号管理' }).click()
  await expect(filter).toHaveValue('')
  await expect(page.getByText('SF-2026-001')).toBeVisible()
  await expect(page.getByRole('button', { name: '上一页' })).toBeDisabled()
  await expect(page.getByRole('button', { name: '预览错误' })).toBeInViewport()
  await page.getByRole('link', { name: '返回前台' }).click()
  await page.getByRole('link', { name: '个人工作区预览' }).click()
  await expect(page.getByRole('heading', { name: '个人门户' })).toBeVisible()
})

test('点击遮罩后焦点仍在弹窗中，Esc 关闭并归还焦点', async ({ page, baseURL }) => {
  await page.goto(new URL('/Admin/Tasks/', baseURL ?? 'http://127.0.0.1:5173').href)
  await expect(page.getByRole('heading', { name: '采集任务' })).toBeVisible()
  const trigger = page.getByRole('button', { name: '预览确认操作' })
  await trigger.click()
  const dialog = page.getByRole('alertdialog')
  const cancel = dialog.getByRole('button', { name: '取消' })
  await expect(cancel).toBeFocused()
  await page.mouse.click(20, 20)
  await expect(cancel).toBeFocused()
  for (const key of ['Tab', 'Shift+Tab']) {
    for (let i = 0; i < 5; i++) {
      await page.keyboard.press(key)
      await expect(dialog.locator('button:focus')).toHaveCount(1)
    }
  }
  await page.keyboard.press('Escape')
  await expect(dialog).toHaveCount(0)
  await expect(trigger).toBeFocused()
})
