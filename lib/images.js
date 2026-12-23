/** 图片附件回传 + 无损 JSON 净化（与 DSH 第一方工具约定一致）。 */
import { readFile } from 'node:fs/promises'
import { basename } from 'node:path'

/** 把 PNG 存成持久附件引用；没有附件服务或失败时降级为文字提示，绝不让工具失败。 */
export async function saveImageRef(ctx, path) {
  let attachments
  try {
    attachments = typeof ctx?.get === 'function' ? ctx.get('attachments') : undefined
  } catch {
    attachments = undefined
  }
  if (!attachments) return { note: '当前部署没有附件服务，图片未内联；请按 png 路径查看该文件。' }
  try {
    const data = await readFile(path)
    const limits = attachments.imageLimits
    if (limits?.maxImageBytes && data.byteLength > limits.maxImageBytes) {
      return { note: `图片 ${data.byteLength} 字节超过单图上限 ${limits.maxImageBytes}，未内联；请按 png 路径查看。` }
    }
    const ref = await attachments.saveImage({ data, mediaType: 'image/png', name: basename(path) })
    return {
      image: {
        attachmentId: ref.attachmentId,
        mediaType: ref.mediaType,
        bytes: ref.bytes,
        width: ref.width,
        height: ref.height,
        ...(ref.name === undefined ? {} : { name: ref.name }),
        ...(ref.originalDimensions === undefined ? {} : { originalDimensions: { ...ref.originalDimensions } }),
      },
    }
  } catch (error) {
    return { note: `图片未能附加到本次对话：${error?.message ?? error}。请按 png 路径查看该文件。` }
  }
}

/** 去掉 undefined 键、NaN/±Infinity/-0、类实例，保证 DSH walkJsonValue 校验通过。 */
export function toLossless(value) {
  return sanitize(value, new WeakSet())
}

function sanitize(value, seen) {
  if (value === null || value === undefined) return null
  if (typeof value === 'number') {
    if (!Number.isFinite(value)) return null
    return Object.is(value, -0) ? 0 : value
  }
  if (typeof value === 'string' || typeof value === 'boolean') return value
  if (typeof value === 'bigint') return String(value)
  if (typeof value !== 'object') return null
  if (seen.has(value)) return null
  seen.add(value)
  try {
    if (Array.isArray(value)) return value.map((item) => sanitize(item, seen))
    const out = {}
    for (const key of Object.keys(value)) {
      if (value[key] === undefined) continue
      out[key] = sanitize(value[key], seen)
    }
    return out
  } finally {
    seen.delete(value)
  }
}

/** 由结果值拼装内容块：文字 + 可选 PNG 附件。 */
export function contentFrom(value, text) {
  const parts = [{ type: 'text', text: String(text ?? '') }]
  if (value?.pngNote) parts.push({ type: 'text', text: `（${value.pngNote}）` })
  if (value?.image) parts.push({ type: 'image', attachment: value.image })
  return parts
}
