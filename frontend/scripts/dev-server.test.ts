// @vitest-environment node
import { EventEmitter } from 'node:events'
import { existsSync } from 'node:fs'
import { IncomingMessage } from 'node:http'
import { Socket } from 'node:net'
import type { HttpProxy } from 'vite'
import { expect, it, vi } from 'vitest'
import { devServer } from './dev-server'

vi.mock('node:fs', () => ({ existsSync: vi.fn() }))

it('页面预览、测试和构建无需证书，HTTPS 开发模式缺少私钥时拒绝启动', () => {
  vi.mocked(existsSync).mockImplementation((path) => !String(path).endsWith('-key.pem'))
  const local = { host: '127.0.0.1', port: 5173, strictPort: true }
  expect(devServer({ command: 'serve', mode: 'development' })).toEqual(local)
  expect(devServer({ command: 'serve', mode: 'test' })).toEqual(local)
  expect(devServer({ command: 'serve', mode: 'https', isPreview: true })).toEqual(local)
  expect(devServer({ command: 'build', mode: 'https' })).toEqual(local)
  expect(() => devServer({ command: 'serve', mode: 'https' })).toThrow('localhost-key.pem')
})

it('仅转发 /api/v1 范围内的原始请求，调试和错误日志不保留查询', () => {
  vi.mocked(existsSync).mockReturnValue(true)
  const server = devServer({ command: 'serve', mode: 'https' })
  expect(server.https?.cert).toEqual(expect.stringMatching(/localhost\.pem$/))
  const [entry] = Object.entries(server.proxy ?? {})
  if (!entry || typeof entry[1] === 'string') throw new Error('缺少接口代理配置')
  const [prefix, options] = entry
  expect('/api/v10/search').not.toMatch(new RegExp(prefix))
  expect(options.target).toBe('http://127.0.0.1:8080')
  expect(options.changeOrigin).toBe(false)
  const events = new EventEmitter()
  options.configure?.(events as HttpProxy.ProxyServer, options)
  const req = new IncomingMessage(new Socket())
  for (const path of ['/api/v1', '/api/v1?q=a', '/api/v1/search?q=a%2Fb']) {
    expect(path).toMatch(new RegExp(prefix))
    req.url = path
    expect(options.bypass?.(req, undefined, options)).toBeUndefined()
    expect(req.url).toBe('/api/v1')
    events.emit('start', req)
    expect(req.url).toBe(path)
    events.emit('error', new Error(), req)
    expect(req.url).toBe('/api/v1')
  }
  for (const path of ['/api/v1/../admin', '/api/v1/%2e%2e/admin', '/api/v1//other']) {
    req.url = path
    expect(options.bypass?.(req, undefined, options)).toBe(false)
  }
})
