import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { ApiError, api, errorMessage, getToken, setToken, type MeOut, type SettingsOut, type TokenOut, type UserOut } from '../lib/client'

interface AuthContextValue {
  user: UserOut | null
  settings: SettingsOut | null
  loading: boolean
  login: (email: string, password: string) => Promise<UserOut>
  register: (input: { name: string; email: string; password: string }) => Promise<UserOut>
  logout: () => void
  refreshMe: () => Promise<void>
  setSettings: (settings: SettingsOut) => void
}

const AuthContext = createContext<AuthContextValue | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<UserOut | null>(null)
  const [settings, setSettings] = useState<SettingsOut | null>(null)
  const [loading, setLoading] = useState(true)

  const clearAuth = useCallback(() => {
    setToken(null)
    setUser(null)
    setSettings(null)
  }, [])

  const loadMe = useCallback(async () => {
    const me = await api.get<MeOut>('/api/auth/me')
    setUser(me.user)
    setSettings(me.settings)
  }, [])

  const logout = useCallback(() => {
    clearAuth()
  }, [clearAuth])

  const refreshMe = useCallback(async () => {
    try {
      await loadMe()
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) logout()
      throw error
    }
  }, [loadMe, logout])

  const login = useCallback(
    async (email: string, password: string) => {
      const token = await api.post<TokenOut>('/api/auth/login', { email, password })
      setToken(token.access_token)
      await loadMe()
      return token.user
    },
    [loadMe],
  )

  const register = useCallback(
    async (input: { name: string; email: string; password: string }) => {
      const token = await api.post<TokenOut>('/api/auth/register', input)
      setToken(token.access_token)
      await loadMe()
      return token.user
    },
    [loadMe],
  )

  useEffect(() => {
    let active = true
    const boot = async () => {
      if (!getToken()) {
        setLoading(false)
        return
      }
      try {
        await loadMe()
      } catch {
        if (active) clearAuth()
      } finally {
        if (active) setLoading(false)
      }
    }
    void boot()
    return () => {
      active = false
    }
  }, [clearAuth, loadMe])

  useEffect(() => {
    const onUnauthorized = () => clearAuth()
    window.addEventListener('roadguard:unauthorized', onUnauthorized)
    return () => window.removeEventListener('roadguard:unauthorized', onUnauthorized)
  }, [clearAuth])

  const value = useMemo<AuthContextValue>(
    () => ({ user, settings, loading, login, register, logout, refreshMe, setSettings }),
    [user, settings, loading, login, register, logout, refreshMe],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext)
  if (!context) throw new Error('useAuth must be used inside AuthProvider')
  return context
}

export function describeAuthError(error: unknown): string {
  return errorMessage(error)
}
