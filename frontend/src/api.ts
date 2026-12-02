export type DocumentRecord = {
  id: string
  title: string
  original_name: string
  language: string | null
  size_bytes: number
  page_count: number | null
  created_at: string
  status: "uploaded" | "processing" | "ready" | "failed"
  error: string | null
}

export type Chunk = { id: string; page: number; text: string }
export type SearchMode = "lexical" | "dense" | "hybrid" | "hybrid_rerank"
export const modes: Record<SearchMode, string> = {
  lexical: "Лексический",
  dense: "Векторный",
  hybrid: "Гибридный",
  hybrid_rerank: "Гибридный с реранжированием",
}
export type Hit = {
  chunk_id: string; document_id: string; document_title: string
  page: number; text: string; mode: SearchMode; score: number
}
export type Citation = {
  chunk_id: string; document_id: string; document_title: string
  page: number; label: string; quote: string
}
export type ResponseData = {
  results: Hit[]; latency_ms: number; answer?: string
  status?: "answered" | "insufficient" | "unavailable"; citations?: Citation[]
}
export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch("/api" + path, init)
  if (!response.ok) {
    const details = await response.json().catch(() => null)
    throw new Error(details?.error?.message || `Ошибка запроса (HTTP ${response.status})`)
  }
  return response.status === 204 ? undefined as T : response.json()
}
export function message(error: unknown) {
  return error instanceof TypeError ? "Нет соединения с сервисом. Проверьте подключение." :
    error instanceof Error ? error.message : "Не удалось выполнить запрос."
}
export function pdfUrl(id: string, page = 1) {
  return `/api/documents/${encodeURIComponent(id)}/file#page=${page}`
}
export async function allDocuments(signal?: AbortSignal) {
  const documents: DocumentRecord[] = []
  const limit = 100
  while (true) {
    const batch = await api<DocumentRecord[]>(`/documents?limit=${limit}&offset=${documents.length}`, { signal })
    documents.push(...batch)
    if (batch.length < limit) return documents
  }
}
