declare module 'virtual:api-responses' {
  // JSON 正文使用校验函数，下载使用媒体类型列表，204 没有正文。
  type SuccessResponse = ((value: unknown) => boolean) | readonly string[] | null
  export const successResponses: Readonly<Record<string, SuccessResponse>>
  export function isProblem(
    value: unknown,
  ): value is import('./generated/schema').components['schemas']['Problem']
}
