import type { ApiResult } from './contract'
import type { components } from './generated/schema'

type Problem = components['schemas']['Problem']
type Detail = components['schemas']['ParameterIssue']
type ErrorCode = Problem['code'] | 'NETWORK_ERROR' | 'INVALID_RESPONSE'

const messages = {
  INVALID_INPUT: '请检查输入内容后再提交。',
  UNAUTHENTICATED: '登录已失效，请重新登录。',
  FORBIDDEN: '请求未获授权，请核对权限或刷新页面后重试。',
  NOT_FOUND: '资料不存在或已不可见。',
  CONFLICT: '操作发生冲突，请先核对最新状态。',
  PAYLOAD_TOO_LARGE: '文件过大，请更换文件。',
  UNSUPPORTED_MEDIA_TYPE: '不支持该内容类型，请检查文件格式。',
  INVALID_EVIDENCE: '证明材料未通过校验，请修改后再提交。',
  RATE_LIMITED: '请求过于频繁，请稍后重试。',
  INTERNAL_ERROR: '服务发生错误，请稍后核对处理结果。',
  SERVICE_UNAVAILABLE: '服务暂不可用，请稍后重试。',
  SOURCE_NOT_APPROVED: '该来源尚未获准使用。',
  AUDIT_WRITE_FAILED: '操作记录保存失败，请核对处理结果。',
  NETWORK_ERROR: '网络连接中断，请检查连接并核对处理结果。',
  INVALID_RESPONSE: '服务响应格式异常，请核对处理结果。',
} satisfies Record<ErrorCode, string>

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: ErrorCode,
    readonly requestId: string,
    message = messages[code],
    readonly currentVersion?: number,
    readonly details: Detail[] = [],
    readonly retryAfter: number | null = null,
  ) {
    super(message)
    this.name = 'ApiError'
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function isDetail(value: unknown): value is Detail {
  return isRecord(value) && typeof value.name === 'string' && typeof value.reason === 'string'
}

function hint(
  code: ErrorCode,
  operation: string,
  version: number | undefined,
  wait: number | null,
) {
  if (code === 'UNAUTHENTICATED' && operation === 'POST /sessions') return '登录名或密码错误。'
  if (code === 'RATE_LIMITED' && wait !== null) return '请求过于频繁，请在 ' + wait + ' 秒后重试。'
  if (code === 'CONFLICT') {
    if (operation === 'GET /search') return '检索凭据已失效，请从第一页重新查询。'
    if (operation === 'POST /registrations') return '登录名已使用，请登录或更换登录名。'
    if (version !== undefined) return '资料已更新到第 ' + version + ' 版，请核对后再提交。'
  }
  return messages[code]
}

function problem(
  status: number,
  requestId: string,
  operation: string,
  wait: number | null,
  value: unknown,
) {
  // 反向代理可能只返回错误页。页面只显示本地提示，不能展示原始正文或异常堆栈。
  const fallback = [502, 503, 504].includes(status) ? 'SERVICE_UNAVAILABLE' : 'INVALID_RESPONSE'
  if (
    !isRecord(value) ||
    typeof value.code !== 'string' ||
    !Object.hasOwn(messages, value.code) ||
    typeof value.message !== 'string'
  ) {
    return new ApiError(status, fallback, requestId)
  }
  const code = value.code as ErrorCode
  const version =
    typeof value.current_version === 'number' && Number.isSafeInteger(value.current_version)
      ? value.current_version
      : undefined
  const details = Array.isArray(value.details) ? value.details.filter(isDetail) : []
  return new ApiError(
    status,
    code,
    requestId,
    hint(code, operation, version, wait),
    version,
    details,
    wait,
  )
}

export async function readResponse(
  response: Response,
  method: string,
  path: string,
  requestId: string,
): Promise<ApiResult<unknown>> {
  const { headers, status } = response
  const seconds = headers.get('Retry-After')
  const retryAfter =
    seconds && /^\d+$/.test(seconds) && Number.isSafeInteger(Number(seconds))
      ? Number(seconds)
      : null
  const type = headers.get('Content-Type')?.split(';')[0]?.trim().toLowerCase()
  const invalid = new ApiError(status, 'INVALID_RESPONSE', requestId)
  const matches =
    headers.get('X-Request-Id') === requestId && headers.get('X-Schema-Version') === '1.0'
  let data: unknown
  if (matches && status !== 204 && type === 'application/json') {
    try {
      data = await response.json()
    } catch (error) {
      if (!(error instanceof SyntaxError)) throw error
    }
    if (!isRecord(data) || data.request_id !== requestId || data.schema_version !== '1.0')
      data = undefined
  }
  if (!response.ok) throw problem(status, requestId, method + ' ' + path, retryAfter, data)
  if (!matches || (method === 'DELETE') !== (status === 204)) throw invalid
  if (path === '/claims/{application_id}/attachments/{attachment_id}') {
    if (type !== 'application/pdf' && type !== 'image/png' && type !== 'image/jpeg') throw invalid
    data = await response.blob()
  } else if (status !== 204 && !data) {
    throw invalid
  }
  return {
    data,
    status,
    requestId,
    retryAfter,
    location: headers.get('Location'),
    receiptToken: headers.get('Receipt-Token'),
    contentDisposition: headers.get('Content-Disposition'),
  }
}
