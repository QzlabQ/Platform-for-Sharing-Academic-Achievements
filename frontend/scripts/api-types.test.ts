// @vitest-environment node
import { existsSync, mkdtempDisposableSync, readFileSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { pathToFileURL } from 'node:url'
import { expect, expectTypeOf, it } from 'vitest'
import type { components, operations, paths } from '../src/api/generated/schema'
import { generateApiTypes } from './api-types'

const api = `openapi: 3.1.1
info: { title: 样例, version: '1.0' }
paths: {}
components:
  schemas:
    Total: { type: integer }
`

it('缺少生成文件时提示生成命令，修改接口后拒绝旧类型且保留原文件', async ({ onTestFinished }) => {
  const temp = mkdtempDisposableSync(join(tmpdir(), 'scholarflow-api-'))
  onTestFinished(() => temp.remove())
  const source = pathToFileURL(join(temp.path, '接口.yaml'))
  const output = pathToFileURL(join(temp.path, 'generated', 'schema.ts'))
  const check = () => generateApiTypes(source, output, true)
  const generate = () => generateApiTypes(source, output, false)

  writeFileSync(source, api)
  await expect(check()).rejects.toThrow('npm run api:generate')
  expect(existsSync(output)).toBe(false)

  await generate()
  const original = readFileSync(output, 'utf8')
  expect(original).toContain('Total: number')
  writeFileSync(source, api.replaceAll('\n', '\r\n'))
  await check()

  // 修改版本说明不会改变 TypeScript 结构，仍需提醒重新生成。
  writeFileSync(source, api.replace("version: '1.0'", "version: '1.1'"))
  await expect(check()).rejects.toThrow('schema.ts')
  writeFileSync(source, api.replace('integer', 'string'))
  await expect(check()).rejects.toThrow('schema.ts')
  expect(readFileSync(output, 'utf8')).toBe(original)
  await generate()
  expect(readFileSync(output, 'utf8')).toContain('Total: string')
  await check()

  // 即使文件头的摘要未变，也应检查生成的类型正文。
  writeFileSync(output, readFileSync(output, 'utf8').replace('Total: string', 'Total: number'))
  await expect(check()).rejects.toThrow('schema.ts')
})

it('保留登录可选项、资料清空、检索分页和文件传输的类型', () => {
  type Login = paths['/sessions']['post']['requestBody']['content']['application/json']
  type Page = operations['search']['responses'][200]['content']['application/json']
  type Proof = operations['downloadProof']['responses'][200]['content']['application/pdf']
  expectTypeOf<Login>().toEqualTypeOf<{
    login_name: string
    password: string
    remember_me?: boolean
  }>()
  expectTypeOf<components['schemas']['EditProfile']['email']>().toEqualTypeOf<
    string | null | undefined
  >()
  expectTypeOf<Page['total']>().toEqualTypeOf<number>()
  expectTypeOf<Page['has_next']>().toEqualTypeOf<boolean>()
  expectTypeOf<components['schemas']['Upload']['file']>().toEqualTypeOf<Blob>()
  expectTypeOf<Proof>().toEqualTypeOf<Blob>()
})

it('门户设置和认领材料各自要求至少一项有效输入', () => {
  type Settings = components['schemas']['ChangeSettings']
  type Evidence = components['schemas']['SubmitClaim']['evidence']
  expectTypeOf<{ expected_version: number }>().not.toExtend<Settings>()
  expectTypeOf<{ expected_version: number; display_text: string }>().toExtend<Settings>()
  expectTypeOf<{ display_text: string }>().not.toExtend<Settings>()
  expectTypeOf<{ doi: string }>().not.toExtend<Evidence>()
  expectTypeOf<{ orcid: string }>().toExtend<Evidence>()
  expectTypeOf<{ institution_url: string }>().toExtend<Evidence>()
})
