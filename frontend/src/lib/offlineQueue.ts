export type QueueKind = 'hazard' | 'near_miss' | 'sensor_window'

export interface QueuedItem {
  id: string
  kind: QueueKind
  label: string
  path: string
  payload: Record<string, unknown>
  createdAt: number
  attempts: number
  lastError?: string
}

export interface FlushResult {
  sent: number
  failed: number
  remaining: QueuedItem[]
  errors: string[]
}

const KEY = 'roadguard.offline_queue.v1'
const memory = new Map<string, string>()

function storageGet(): string | null {
  try {
    if (typeof localStorage !== 'undefined') return localStorage.getItem(KEY)
  } catch {}
  return memory.get(KEY) ?? null
}

function storageSet(value: string): void {
  try {
    if (typeof localStorage !== 'undefined') {
      localStorage.setItem(KEY, value)
      return
    }
  } catch {}
  memory.set(KEY, value)
}

export function loadQueue(): QueuedItem[] {
  const raw = storageGet()
  if (!raw) return []
  try {
    const parsed = JSON.parse(raw)
    if (!Array.isArray(parsed)) return []
    return parsed.filter((item): item is QueuedItem => Boolean(item && typeof item.id === 'string' && typeof item.path === 'string'))
  } catch {
    return []
  }
}

export function saveQueue(items: QueuedItem[]): void {
  storageSet(JSON.stringify(items))
}

function makeId(): string {
  if (typeof crypto !== 'undefined' && 'randomUUID' in crypto) return crypto.randomUUID()
  return `${Date.now()}-${Math.random().toString(36).slice(2, 10)}`
}

export function enqueue(input: Omit<QueuedItem, 'id' | 'attempts' | 'createdAt'>): QueuedItem {
  const clientEventId =
    typeof input.payload.client_event_id === 'string' && input.payload.client_event_id
      ? input.payload.client_event_id
      : `offline-${makeId()}`.slice(0, 64)
  const item: QueuedItem = {
    ...input,
    payload: { ...input.payload, client_event_id: clientEventId },
    id: makeId(),
    createdAt: Date.now(),
    attempts: 0,
  }
  const items = loadQueue()
  items.push(item)
  saveQueue(items)
  return item
}

export function updateQueued(id: string, patch: Partial<QueuedItem>): void {
  const items = loadQueue().map((item) => (item.id === id ? { ...item, ...patch } : item))
  saveQueue(items)
}

export function removeQueued(id: string): void {
  saveQueue(loadQueue().filter((item) => item.id !== id))
}

export function clearQueue(): void {
  saveQueue([])
  memory.delete(KEY)
}

export type QueueSender = (item: QueuedItem) => Promise<{ ok: boolean; status?: number; detail?: string }>
export async function flushQueue(send: QueueSender): Promise<FlushResult> {
  const items = loadQueue()
  const remaining: QueuedItem[] = []
  const errors: string[] = []
  let sent = 0
  let failed = 0
  for (const item of items) {
    try {
      const result = await send(item)
      if (result.ok) {
        sent += 1
        continue
      }
      failed += 1
      const message = result.detail ?? `Request failed (${result.status ?? 'network'})`
      errors.push(`${item.label}: ${message}`)
      remaining.push({ ...item, attempts: item.attempts + 1, lastError: message })
    } catch (error) {
      failed += 1
      const message = error instanceof Error ? error.message : 'Network unavailable'
      errors.push(`${item.label}: ${message}`)
      remaining.push({ ...item, attempts: item.attempts + 1, lastError: message })
    }
  }
  saveQueue(remaining)
  return { sent, failed, remaining, errors }
}
