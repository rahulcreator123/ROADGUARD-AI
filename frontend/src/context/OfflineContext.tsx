import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { ApiError, api } from '../lib/client'
import { flushQueue, loadQueue, removeQueued, enqueue as enqueueStored, type FlushResult, type QueuedItem } from '../lib/offlineQueue'
import { useToast } from './ToastContext'
import { useAuth } from './AuthContext'

interface OfflineContextValue {
  online: boolean
  queue: QueuedItem[]
  flushing: boolean
  enqueue: (input: Omit<QueuedItem, 'id' | 'attempts' | 'createdAt'>) => QueuedItem
  flush: (silent?: boolean) => Promise<FlushResult | null>
  remove: (id: string) => void
  refreshQueue: () => void
}

const OfflineContext = createContext<OfflineContextValue | null>(null)

export function OfflineProvider({ children }: { children: ReactNode }) {
  const { user } = useAuth()
  const { notify } = useToast()
  const [online, setOnline] = useState(() => (typeof navigator === 'undefined' ? true : navigator.onLine))
  const [queue, setQueue] = useState<QueuedItem[]>(() => loadQueue())
  const [flushing, setFlushing] = useState(false)
  const flushingRef = useRef(false)

  const refreshQueue = useCallback(() => setQueue(loadQueue()), [])

  const enqueue = useCallback((input: Omit<QueuedItem, 'id' | 'attempts' | 'createdAt'>) => {
    const item = enqueueStored(input)
    setQueue(loadQueue())
    return item
  }, [])

  const remove = useCallback((id: string) => {
    removeQueued(id)
    setQueue(loadQueue())
  }, [])

  const flush = useCallback(
    async (silent = false): Promise<FlushResult | null> => {
      if (flushingRef.current) return null
      if (!loadQueue().length) {
        setQueue([])
        return null
      }
      if (!user) {
        if (!silent) notify('Sign in to sync your queued reports.', 'warn')
        return null
      }
      if (typeof navigator !== 'undefined' && !navigator.onLine) {
        if (!silent) notify('Still offline. Queued items stay on this device.', 'warn')
        return null
      }
      flushingRef.current = true
      setFlushing(true)
      try {
        const result = await flushQueue(async (item) => {
          try {
            await api.post(item.path, item.payload)
            return { ok: true }
          } catch (error) {
            if (error instanceof ApiError && error.status >= 400 && error.status < 500) {
              return { ok: false, status: error.status, detail: error.detail }
            }
            return { ok: false, status: error instanceof ApiError ? error.status : 0, detail: error instanceof ApiError ? error.detail : 'Network unavailable' }
          }
        })
        setQueue(result.remaining)
        if (result.sent > 0) {
          notify(`${result.sent} queued item${result.sent === 1 ? '' : 's'} synced.`, 'success')
        }
        if (result.failed > 0 && !silent) {
          notify(`${result.failed} queued item${result.failed === 1 ? '' : 's'} could not be synced: ${result.errors[0] ?? 'try again'}`, 'error')
        }
        return result
      } finally {
        flushingRef.current = false
        setFlushing(false)
        setQueue(loadQueue())
      }
    },
    [notify, user],
  )

  useEffect(() => {
    const goOnline = () => {
      setOnline(true)
      notify('Back online — syncing queued reports.', 'info')
      void flush(true)
    }
    const goOffline = () => {
      setOnline(false)
      notify('You are offline. You can still fill forms; they will queue on this device.', 'warn')
    }
    window.addEventListener('online', goOnline)
    window.addEventListener('offline', goOffline)
    return () => {
      window.removeEventListener('online', goOnline)
      window.removeEventListener('offline', goOffline)
    }
  }, [flush, notify])

  useEffect(() => {
    const onStorage = (event: StorageEvent) => {
      if (event.key === 'roadguard.offline_queue.v1') refreshQueue()
    }
    window.addEventListener('storage', onStorage)
    return () => window.removeEventListener('storage', onStorage)
  }, [refreshQueue])

  const value = useMemo<OfflineContextValue>(
    () => ({ online, queue, flushing, enqueue, flush, remove, refreshQueue }),
    [online, queue, flushing, enqueue, flush, remove, refreshQueue],
  )

  return <OfflineContext.Provider value={value}>{children}</OfflineContext.Provider>
}

export function useOffline(): OfflineContextValue {
  const context = useContext(OfflineContext)
  if (!context) throw new Error('useOffline must be used inside OfflineProvider')
  return context
}
