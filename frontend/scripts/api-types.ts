import { createHash } from 'node:crypto'
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import openapiTS, {
  astToString,
  COMMENT_HEADER,
  transformSchemaObject,
  type SchemaObject,
} from 'openapi-typescript'
import { format, resolveConfig } from 'prettier'
import ts from 'typescript'

export async function generateApiTypes(source: URL, output: URL, checkOnly: boolean) {
  // Windows 工作区可能使用 CRLF。统一换行后，说明、请求限制等未体现在类型中的修改也能被发现。
  const yaml = readFileSync(source, 'utf8').replace(/\r\n?/g, '\n')
  const digest = createHash('sha256').update(yaml).digest('hex')
  const types = await openapiTS(yaml, {
    cwd: new URL('.', source),
    // 有默认值的 remember_me 仍可省略。上传和下载使用浏览器的二进制对象。
    defaultNonNullable: false,
    transform(schema, options) {
      if (schema.type === 'string' && schema.format === 'binary') {
        return ts.factory.createTypeReferenceNode('Blob')
      }

      // 仅声明 required 的分支没有独立类型。沿用所属对象的属性，保留“至少一项”的约束。
      if (!schema.anyOf?.length) return
      const alternatives = []
      for (const branch of schema.anyOf) {
        if (Object.keys(branch).length !== 1 || !('required' in branch) || !branch.required) return
        alternatives.push(branch.required)
      }
      const base =
        '$ref' in schema && typeof schema.$ref === 'string'
          ? options.ctx.resolve<SchemaObject>(schema.$ref)
          : schema
      if (base?.type !== 'object') return
      return ts.factory.createUnionTypeNode(
        alternatives.map((keys) =>
          transformSchemaObject(
            { ...base, anyOf: [], required: [...(base.required ?? []), ...keys] },
            options,
          ),
        ),
      )
    },
  })
  const content = await format(
    `${COMMENT_HEADER}// 接口定义文件摘要 (SHA-256) ${digest}\n\n${astToString(types)}`,
    { ...(await resolveConfig(import.meta.filename)), parser: 'typescript', endOfLine: 'lf' },
  )

  if (checkOnly) {
    if (!existsSync(output) || readFileSync(output, 'utf8') !== content) {
      throw new Error(
        'src/api/generated/schema.ts 缺失或已过期。请在 frontend 运行 npm run api:generate，并提交生成文件。',
      )
    }
    return
  }

  mkdirSync(new URL('.', output), { recursive: true })
  writeFileSync(output, content)
}

if (import.meta.main) {
  const source = new URL('../../docs/构件设计/接口设计/openapi.yaml', import.meta.url)
  const output = new URL('../src/api/generated/schema.ts', import.meta.url)
  try {
    await generateApiTypes(source, output, process.argv.includes('--check'))
  } catch (error) {
    console.error(error instanceof Error ? error.message : error)
    process.exitCode = 1
  }
}
