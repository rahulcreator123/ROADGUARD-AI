import { beforeEach, describe, expect, it } from 'vitest'
import {
  clearQueue,
  enqueue,
  flushQueue,
  loadQueue,
  removeQueued,
  saveQueue,
  updateQueued,
  type QueuedItem,
} from './offlineQueue'

function queueHazard(label = 'Pothole on 100 ft road', payload: Record<string, unknown> = { type: 'pothole' }): QueuedItem {
  return enqueue({ kind: 'hazard', label, path: '/api/reports', payload })
}

describe('offline queue persistence', () => {
  beforeEach(() => {
    clearQueue()
  })

  it('adds a client_event_id when the payload does not include one', () => {
    const item = queueHazard()
    expect(typeof item.payload.client_event_id).toBe('string')
    expect(String(item.payload.client_event_id).startsWith('offline-')).toBe(true)
    expect(item.attempts).toBe(0)
    expect(loadQueue()).toHaveLength(1)
    expect(loadQueue()[0].id).toBe(item.id)
  })

  it('preserves a caller supplied client_event_id', () => {
    const item = queueHazard('Pothole', { type: 'pothole', client_event_id: 'web-123' })
    expect(item.payload.client_event_id).toBe('web-123')
  })

  it('keeps insertion order across multiple kinds', () => {
    const first = queueHazard('First')
    const second = enqueue({ kind: 'near_miss', label: 'Near miss', path: '/api/near-miss', payload: { context: 'junction' } })
    const third = enqueue({ kind: 'sensor_window', label: 'Sensor window', path: '/api/sensors/events', payload: { samples: [] } })
    expect(loadQueue().map((item) => item.id)).toEqual([first.id, second.id, third.id])
  })

  it('updates and removes items by id', () => {
    const item = queueHazard()
    updateQueued(item.id, { attempts: 2, lastError: 'Network unavailable' })
    expect(loadQueue()[0].attempts).toBe(2)
    expect(loadQueue()[0].lastError).toBe('Network unavailable')
    removeQueued(item.id)
    expect(loadQueue()).toHaveLength(0)
  })

  it('ignores malformed stored data', () => {
    const store = new Map<string, string>()
    const fake = {
      getItem: (key: string) => store.get(key) ?? null,
      setItem: (key: string, value: string) => void store.set(key, value),
      removeItem: (key: string) => void store.delete(key),
      clear: () => store.clear(),
      key: () => null,
      length: 0,
    }
    const globals = globalThis as unknown as { localStorage?: Storage }
    const previous = globals.localStorage
    globals.localStorage = fake as unknown as Storage
    try {
      fake.setItem('roadguard.offline_queue.v1', '{not json')
      expect(loadQueue()).toEqual([])
      fake.setItem('roadguard.offline_queue.v1', JSON.stringify([{ id: 'x' }, { id: 'ok', path: '/api/reports', kind: 'hazard', label: 'A', payload: {}, createdAt: 1, attempts: 0 }]))
      expect(loadQueue().map((item) => item.id)).toEqual(['ok'])
    } finally {
      if (previous === undefined) delete globals.localStorage
      else globals.localStorage = previous
    }
  })
})

describe('flushQueue', () => {
  beforeEach(() => {
    clearQueue()
  })

  it('sends successful items and keeps failed ones with attempt details', async () => {
    const a = queueHazard('A')
    const b = queueHazard('B')
    const c = queueHazard('C')
    const result = await flushQueue(async (item) => {
      if (item.id === a.id) return { ok: true }
      if (item.id === b.id) throw new Error('Network unavailable')
      return { ok: false, status: 422, detail: 'Location text is required' }
    })
    expect(result.sent).toBe(1)
    expect(result.failed).toBe(2)
    expect(result.remaining.map((item) => item.id)).toEqual([b.id, c.id])
    expect(result.remaining[0].attempts).toBe(1)
    expect(result.remaining[0].lastError).toBe('Network unavailable')
    expect(result.remaining[1].lastError).toBe('Location text is required')
    expect(result.errors).toEqual(['B: Network unavailable', 'C: Location text is required'])
    expect(loadQueue().map((item) => item.id)).toEqual([b.id, c.id])
  })

  it('removes items that succeed on a later sync and clears the queue when empty', async () => {
    const b = queueHazard('B')
    const c = queueHazard('C')
    saveQueue([
      { ...b, attempts: 1, lastError: 'Network unavailable' },
      { ...c, attempts: 1, lastError: 'Location text is required' },
    ])
    const result = await flushQueue(async () => ({ ok: true }))
    expect(result.sent).toBe(2)
    expect(result.failed).toBe(0)
    expect(result.remaining).toEqual([])
    expect(loadQueue()).toEqual([])
  })

  it('handles an empty queue without calling the sender', async () => {
    let calls = 0
    const result = await flushQueue(async () => {
      calls += 1
      return { ok: true }
    })
    expect(calls).toBe(0)
    expect(result).toEqual({ sent: 0, failed: 0, remaining: [], errors: [] })
  })
})
