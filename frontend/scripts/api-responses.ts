import { validator, type Schema } from '@exodus/schemasafe'
import { parseYaml } from '@redocly/openapi-core'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import type { OpenAPI3 } from 'openapi-typescript'
import type { Plugin } from 'vite'

const source = fileURLToPath(new URL('../../docs/构件设计/接口设计/openapi.yaml', import.meta.url))
const moduleId = 'virtual:api-responses'

function compileResponses(document: OpenAPI3) {
  const code: string[] = []
  const validators = new Map<string, string>()
  // 多个操作会返回同一种资料。每种正文只编译一次，浏览器无需加载 YAML 和编译器。
  function compile(ref: string) {
    const existing = validators.get(ref)
    if (existing) return existing
    const name = 'validate' + validators.size
    const check = validator(
      { $ref: 'openapi.yaml' + ref },
      {
        schemas: { 'openapi.yaml': document as Schema },
        $schemaDefault: 'https://json-schema.org/draft/2020-12/schema',
        formatAssertion: true,
      },
    )
    code.push('const ' + name + ' = ' + check.toModule())
    validators.set(ref, name)
    return name
  }

  const entries: string[] = []
  for (const [path, item] of Object.entries(document.paths ?? {})) {
    if ('$ref' in item) throw new Error('接口路径须直接声明操作 ' + path)
    for (const method of ['get', 'post', 'put', 'patch', 'delete'] as const) {
      const operation = item[method]
      if (!operation) continue
      if ('$ref' in operation) throw new Error('接口操作须直接声明响应 ' + path)
      for (const [status, response] of Object.entries(operation.responses ?? {})) {
        if (!status.startsWith('2')) continue
        const key = [method.toUpperCase(), path, status].join(' ')
        const field = JSON.stringify(key) + ': '
        if ('$ref' in response) throw new Error('成功响应须直接声明内容 ' + key)
        const content = response.content ?? {}
        const json = content['application/json']?.schema
        if (status === '204') {
          entries.push(field + 'null')
        } else if (json && '$ref' in json) {
          entries.push(field + compile(json.$ref))
        } else if (
          Object.keys(content).length &&
          Object.values(content).every(
            ({ schema }) => schema && 'format' in schema && schema.format === 'binary',
          )
        ) {
          entries.push(field + JSON.stringify(Object.keys(content)))
        } else {
          throw new Error('无法生成响应校验规则 ' + key)
        }
      }
    }
  }
  const problem = compile('#/components/schemas/Problem')
  return [
    ...code,
    'export const isProblem = ' + problem,
    'export const successResponses = {' + entries.join(',') + '}',
  ].join('\n')
}

export function apiResponses(): Plugin {
  return {
    name: 'scholarflow-api-responses',
    resolveId(id) {
      if (id === moduleId) return '\0' + id
    },
    load(id) {
      if (id !== '\0' + moduleId) return
      this.addWatchFile(source)
      return {
        code: compileResponses(parseYaml(readFileSync(source, 'utf8')) as OpenAPI3),
        moduleSideEffects: false,
      }
    },
  }
}
