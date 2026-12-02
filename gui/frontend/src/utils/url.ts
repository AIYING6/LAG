import { API_BASE_URL } from '@/lib/api'

const isAbsoluteHttpUrl = (value: string) => /^https?:\/\//i.test(value)

/**
 * 将后端返回的资源路径（如 `/uploads/avatars/...`）解析为可访问的 URL。
 * - 开发环境：API_BASE_URL 为空，保持相对路径，交给 Vite proxy 处理
 * - 生产环境：若 API_BASE_URL 为绝对地址，则自动拼接为绝对资源 URL
 */
export function resolveApiAssetUrl(path?: string | null): string | null {
  if (!path) return null
  if (isAbsoluteHttpUrl(path)) return path

  // 典型后端返回：/uploads/avatars/xxx.jpg
  if (path.startsWith('/') && API_BASE_URL && isAbsoluteHttpUrl(API_BASE_URL)) {
    return `${API_BASE_URL.replace(/\/$/, '')}${path}`
  }

  return path
}

