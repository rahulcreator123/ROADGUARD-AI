import { describe, expect, it } from 'vitest'
import {
  extractErrorDetail,
  fmtCoord,
  newClientEventId,
  parseApiDate,
  pct,
  riskColor,
  round1,
  safeJson,
  scoreLevel,
  incidentStatusTone,
  reportStatusTone,
  severityTone,
  timeAgo,
  titleCase,
} from './format'

describe('scoreLevel', () => {
  it('maps scores to the documented risk bands', () => {
    expect(scoreLevel(0)).toBe('low')
    expect(scoreLevel(24.9)).toBe('low')
    expect(scoreLevel(25)).toBe('moderate')
    expect(scoreLevel(49.99)).toBe('moderate')
    expect(scoreLevel(50)).toBe('high')
    expect(scoreLevel(74.9)).toBe('high')
    expect(scoreLevel(75)).toBe('critical')
    expect(scoreLevel(100)).toBe('critical')
  })
})

describe('riskColor', () => {
  it('returns palette colours and a fallback for unknown levels', () => {
    expect(riskColor('low')).toBe('#34d399')
    expect(riskColor('moderate')).toBe('#fbbf24')
    expect(riskColor('high')).toBe('#fb923c')
    expect(riskColor('critical')).toBe('#f87171')
    expect(riskColor('unknown')).toBe('#94a3b8')
  })
})

describe('parseApiDate', () => {
  it('treats naive backend timestamps as UTC', () => {
    const parsed = parseApiDate('2026-01-02T03:04:05')
    expect(parsed?.toISOString()).toBe('2026-01-02T03:04:05.000Z')
  })

  it('preserves explicit timezone offsets', () => {
    expect(parseApiDate('2026-01-02T03:04:05Z')?.toISOString()).toBe('2026-01-02T03:04:05.000Z')
    expect(parseApiDate('2026-01-02T08:34:05+05:30')?.toISOString()).toBe('2026-01-02T03:04:05.000Z')
  })

  it('returns null for missing or invalid values', () => {
    expect(parseApiDate(null)).toBeNull()
    expect(parseApiDate(undefined)).toBeNull()
    expect(parseApiDate('')).toBeNull()
    expect(parseApiDate('not-a-date')).toBeNull()
  })
})

describe('number formatting', () => {
  it('formats percentages and rounds to one decimal', () => {
    expect(pct(0.1234, 1)).toBe('12.3%')
    expect(pct(0.5)).toBe('50%')
    expect(pct(null)).toBe('—')
    expect(pct(undefined)).toBe('—')
    expect(pct(Number.NaN)).toBe('—')
    expect(round1(3.14159)).toBe('3.1')
    expect(round1(0)).toBe('0.0')
    expect(round1(null)).toBe('—')
  })

  it('formats coordinates and handles missing fixes', () => {
    expect(fmtCoord(13.0827, 80.2707)).toBe('13.08270, 80.27070')
    expect(fmtCoord(null, 80.27)).toBe('Location unavailable')
    expect(fmtCoord(13.08, undefined)).toBe('Location unavailable')
  })

  it('formats relative time', () => {
    const ago = (seconds: number) => new Date(Date.now() - seconds * 1000).toISOString()
    expect(timeAgo(ago(5))).toBe('just now')
    expect(timeAgo(ago(300))).toBe('5m ago')
    expect(timeAgo(ago(7200))).toBe('2h ago')
    expect(timeAgo(ago(172800))).toBe('2d ago')
    expect(timeAgo(null)).toBe('—')
  })
})

describe('tone helpers', () => {
  it('maps report moderation statuses', () => {
    expect(reportStatusTone('verified')).toBe('success')
    expect(reportStatusTone('reported')).toBe('info')
    expect(reportStatusTone('rejected')).toBe('danger')
    expect(reportStatusTone('other')).toBe('neutral')
  })

  it('maps incident workflow statuses', () => {
    expect(incidentStatusTone('escalated_simulated')).toBe('danger')
    expect(incidentStatusTone('awaiting_confirmation')).toBe('warn')
    expect(incidentStatusTone('confirmed')).toBe('warn')
    expect(incidentStatusTone('resolved')).toBe('success')
    expect(incidentStatusTone('cancelled_false_alarm')).toBe('neutral')
  })

  it('maps severities', () => {
    expect(severityTone('critical')).toBe('danger')
    expect(severityTone('high')).toBe('danger')
    expect(severityTone('moderate')).toBe('warn')
    expect(severityTone('medium')).toBe('warn')
    expect(severityTone('warning')).toBe('warn')
    expect(severityTone('low')).toBe('info')
    expect(severityTone('info')).toBe('info')
    expect(severityTone('anything')).toBe('neutral')
  })
})

describe('titleCase and ids', () => {
  it('turns snake case into title case', () => {
    expect(titleCase('pedestrian_conflict')).toBe('Pedestrian Conflict')
    expect(titleCase('other')).toBe('Other')
  })

  it('creates prefixed client event ids within 64 characters', () => {
    const first = newClientEventId('evt')
    const second = newClientEventId('evt')
    expect(first.startsWith('evt-')).toBe(true)
    expect(first.length).toBeLessThanOrEqual(64)
    expect(first).not.toBe(second)
    expect(newClientEventId('x'.repeat(80)).length).toBe(64)
  })
})

describe('safeJson', () => {
  it('parses valid JSON and falls back on bad input', () => {
    expect(safeJson('{"a":1}', {})).toEqual({ a: 1 })
    expect(safeJson('{bad', { fallback: true })).toEqual({ fallback: true })
    expect(safeJson(null, [])).toEqual([])
  })
})

describe('extractErrorDetail', () => {
  it('reads string and structured error payloads', () => {
    expect(extractErrorDetail('Denied')).toBe('Denied')
    expect(extractErrorDetail({ detail: 'Not found' })).toBe('Not found')
    expect(extractErrorDetail({ message: 'Upstream failed' })).toBe('Upstream failed')
    expect(extractErrorDetail(null)).toBe('Request failed')
  })

  it('flattens FastAPI validation detail arrays', () => {
    const payload = {
      detail: [
        { loc: ['body', 'email'], msg: 'value is not a valid email address' },
        { loc: ['body', 'password'], msg: 'String should have at least 8 characters' },
      ],
    }
    expect(extractErrorDetail(payload)).toBe(
      'email: value is not a valid email address; password: String should have at least 8 characters',
    )
  })

  it('joins plain string detail entries', () => {
    expect(extractErrorDetail({ detail: ['first', 'second'] })).toBe('first; second')
  })
})
