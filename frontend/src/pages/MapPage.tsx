import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'

import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import {
  api,
  buildQuery,
  errorMessage,
  type ForecastOut,
  type HotspotListOut,
  type HotspotOut,
  type IncidentMapOut,
  type SegmentListOut,
  type SegmentRiskOut,
} from '../lib/client'
import { fmtDateTime, INCIDENT_STATUS_LABELS, LEVEL_LABELS, PRIORITY_LABELS, riskColor } from '../lib/format'
import { Icon } from '../components/Icons'
import { Badge, Button, Card, EmptyState, ErrorBlock, LoadingBlock, Meter, PageHeader, ScoreRing, Sparkline } from '../components/ui'

const LEVELS = ['low', 'moderate', 'high', 'critical'] as const

function nearestSegment(segments: SegmentRiskOut[], lat: number, lon: number): SegmentRiskOut | null {
  let best: SegmentRiskOut | null = null
  let bestDist = Infinity
  for (const segment of segments) {
    const d = (segment.centroid_lat - lat) ** 2 + (segment.centroid_lon - lon) ** 2
    if (d < bestDist) {
      bestDist = d
      best = segment
    }
  }
  return best
}

export function MapPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const [segments, setSegments] = useState<SegmentListOut | null>(null)
  const [hotspots, setHotspots] = useState<HotspotListOut | null>(null)
  const [incidentPoints, setIncidentPoints] = useState<IncidentMapOut | null>(null)
  const [hotspotDays, setHotspotDays] = useState(45)
  const [hotspotEps, setHotspotEps] = useState(0.25)
  const [showRisk, setShowRisk] = useState(true)
  const [showHotspots, setShowHotspots] = useState(true)
  const [showIncidents, setShowIncidents] = useState(true)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [hotspotsLoading, setHotspotsLoading] = useState(false)
  const [focusedHotspot, setFocusedHotspot] = useState<HotspotOut | null>(null)
  const [forecast, setForecast] = useState<ForecastOut | null>(null)
  const [forecastLoading, setForecastLoading] = useState(false)
  const [forecastHorizon, setForecastHorizon] = useState(7)

  const mapEl = useRef<HTMLDivElement | null>(null)
  const mapRef = useRef<L.Map | null>(null)
  const riskLayer = useRef<L.LayerGroup | null>(null)
  const hotspotLayer = useRef<L.LayerGroup | null>(null)
  const incidentLayer = useRef<L.LayerGroup | null>(null)
  const fittedRef = useRef(false)
  const lastSelectedRef = useRef<string | null>(null)

  const loadCore = useCallback(async () => {
    setError(null)
    try {
      const [seg, mapIncidents] = await Promise.all([
        api.get<SegmentListOut>('/api/risk/segments'),
        api.get<IncidentMapOut>('/api/incidents/map?days=90'),
      ])
      setSegments(seg)
      setIncidentPoints(mapIncidents)
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setLoading(false)
    }
  }, [])

  const loadHotspots = useCallback(async (days: number, eps: number) => {
    setHotspotsLoading(true)
    try {
      const data = await api.get<HotspotListOut>(`/api/risk/hotspots${buildQuery({ days, eps_km: eps, min_samples: 2 })}`)
      setHotspots(data)
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setHotspotsLoading(false)
    }
  }, [])

  useEffect(() => {
    void loadCore()
  }, [loadCore])

  useEffect(() => {
    void loadHotspots(hotspotDays, hotspotEps)
  }, [hotspotDays, hotspotEps, loadHotspots])

  const sorted = useMemo(
    () => (segments ? [...segments.items].sort((a, b) => b.risk.score - a.risk.score) : []),
    [segments],
  )

  const selectedCode = searchParams.get('segment') ?? sorted[0]?.code ?? null
  const selected = useMemo(
    () => sorted.find((segment) => segment.code === selectedCode) ?? sorted[0] ?? null,
    [sorted, selectedCode],
  )

  const chooseSegment = useCallback(
    (code: string) => {
      setSearchParams({ segment: code }, { replace: true })
    },
    [setSearchParams],
  )

  useEffect(() => {
    if (!selected) return
    let active = true
    setForecastLoading(true)
    api
      .get<ForecastOut>(`/api/risk/forecast${buildQuery({ segment_id: selected.id, horizon_days: forecastHorizon })}`)
      .then((data) => {
        if (active) setForecast(data)
      })
      .catch(() => {
        if (active) setForecast(null)
      })
      .finally(() => {
        if (active) setForecastLoading(false)
      })
    return () => {
      active = false
    }
  }, [selected, forecastHorizon])

  useEffect(() => {
    if (!mapEl.current || mapRef.current) return
    const map = L.map(mapEl.current, { zoomControl: false, attributionControl: true, minZoom: 10, maxZoom: 18 })
    map.setView([13.03, 80.2], 12)
    L.control.zoom({ position: 'bottomright' }).addTo(map)
    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    }).addTo(map)
    riskLayer.current = L.layerGroup().addTo(map)
    hotspotLayer.current = L.layerGroup().addTo(map)
    incidentLayer.current = L.layerGroup().addTo(map)
    mapRef.current = map
    return () => {
      map.remove()
      mapRef.current = null
      riskLayer.current = null
      hotspotLayer.current = null
      incidentLayer.current = null
      fittedRef.current = false
    }
  }, [loading])

  useEffect(() => {
    const map = mapRef.current
    const group = riskLayer.current
    if (!map || !group || !segments) return
    group.clearLayers()
    const bounds = L.latLngBounds([])
    for (const segment of segments.items) {
      const isSelected = selected?.code === segment.code
      const color = riskColor(segment.risk.level)
      if (segment.geometry && segment.geometry.length > 1) {
        const line = L.polyline(segment.geometry as [number, number][], {
          color,
          weight: isSelected ? 9 : 4,
          opacity: isSelected ? 1 : 0.62,
          lineCap: 'round',
        })
        line.on('click', () => chooseSegment(segment.code))
        line.bindTooltip(`${segment.code} · ${segment.name} · risk ${segment.risk.score.toFixed(1)} (${LEVEL_LABELS[segment.risk.level] ?? segment.risk.level})`, { sticky: true })
        line.addTo(group)
        if (isSelected) line.bringToFront()
        segment.geometry.forEach(([lat, lng]) => bounds.extend([lat, lng]))
      }
      const marker = L.circleMarker([segment.centroid_lat, segment.centroid_lon], {
        radius: isSelected ? 9 : 6,
        color: '#07111c',
        weight: 2,
        fillColor: color,
        fillOpacity: 1,
      })
      marker.on('click', () => chooseSegment(segment.code))
      marker.bindTooltip(`${segment.code} · ${segment.name}`, { direction: 'top', offset: [0, -6] })
      marker.addTo(group)
      if (isSelected) marker.bringToFront()
    }
    if (showRisk && !fittedRef.current && bounds.isValid()) {
      map.fitBounds(bounds, { padding: [36, 36] })
      fittedRef.current = true
    }
    if (selected && lastSelectedRef.current !== selected.code) {
      lastSelectedRef.current = selected.code
      map.panTo([selected.centroid_lat, selected.centroid_lon], { animate: true, duration: 0.45 })
    }
  }, [segments, selected, showRisk, chooseSegment])

  useEffect(() => {
    const map = mapRef.current
    const group = hotspotLayer.current
    if (!map || !group) return
    group.clearLayers()
    if (!showHotspots || !hotspots) return
    for (const spot of hotspots.items) {
      const marker = L.circleMarker([spot.centroid_lat, spot.centroid_lon], {
        radius: 10 + Math.min(12, spot.report_count * 0.9),
        color: '#fbbf24',
        weight: focusedHotspot?.cluster_id === spot.cluster_id ? 3 : 1.5,
        dashArray: '4 4',
        fillColor: '#fbbf24',
        fillOpacity: focusedHotspot?.cluster_id === spot.cluster_id ? 0.32 : 0.14,
      })
      marker.on('click', () => {
        setFocusedHotspot(spot)
        const near = segments ? nearestSegment(segments.items, spot.centroid_lat, spot.centroid_lon) : null
        if (near) chooseSegment(near.code)
        map.panTo([spot.centroid_lat, spot.centroid_lon], { animate: true, duration: 0.45 })
      })
      marker.bindTooltip(`${spot.label} · ${spot.report_count} reports · hotspot risk ${spot.risk_score.toFixed(1)}`, { direction: 'top', offset: [0, -8] })
      marker.addTo(group)
    }
  }, [hotspots, showHotspots, focusedHotspot, segments, chooseSegment])

  useEffect(() => {
    const map = mapRef.current
    const group = incidentLayer.current
    if (!map || !group) return
    group.clearLayers()
    if (!showIncidents || !incidentPoints) return
    for (const point of incidentPoints.items) {
      const color = point.priority === 'P1' ? '#f87171' : point.priority === 'P2' ? '#fb923c' : '#fbbf24'
      const marker = L.circleMarker([point.lat, point.lon], {
        radius: 8,
        color,
        weight: 2,
        fillColor: color,
        fillOpacity: 0.3,
      })
      marker.bindTooltip(
        `${point.public_id} · ${PRIORITY_LABELS[point.priority] ?? point.priority} · ${INCIDENT_STATUS_LABELS[point.status] ?? point.status}<br/><span style="font-size:11px">Approximate location — privacy-rounded</span>`,
        { direction: 'top', offset: [0, -8] },
      )
      marker.bindPopup(
        `<strong>${point.public_id}</strong><br/>${INCIDENT_STATUS_LABELS[point.status] ?? point.status}<br/><span style="font-size:11px">${point.note}</span>`,
      )
      marker.addTo(group)
    }
  }, [incidentPoints, showIncidents])

  const trendTone = selected?.risk.trend === 'rising' ? 'high' : selected?.risk.trend === 'falling' ? 'success' : 'neutral'

  return (
    <div className="page">
      <PageHeader
        eyebrow="Prevent"
        title="Risk Map"
        subtitle="Every segment is a transparent 0–100 composite: road context, reported hazards, near-misses, incidents and exposure. Click any corridor to see why."
        actions={
          selected && (
            <Link to={`/report?segment=${selected.id}`} className="btn btn-primary btn-md">
              <Icon name="alert" size={16} />
              <span>Report hazard on {selected.code}</span>
            </Link>
          )
        }
      />

      {loading && !segments ? (
        <LoadingBlock label="Loading Chennai road segments…" />
      ) : error && !segments ? (
        <ErrorBlock message={error} onRetry={() => void loadCore()} />
      ) : (
        <>
          <div className="map-toolbar card">
            <div className="layer-toggles">
              <label className="check">
                <input type="checkbox" checked={showRisk} onChange={(e) => setShowRisk(e.target.checked)} />
                <span>Risk corridors</span>
              </label>
              <label className="check">
                <input type="checkbox" checked={showHotspots} onChange={(e) => setShowHotspots(e.target.checked)} />
                <span>Report hotspots</span>
              </label>
              <label className="check">
                <input type="checkbox" checked={showIncidents} onChange={(e) => setShowIncidents(e.target.checked)} />
                <span>Approx. incidents</span>
              </label>
            </div>
            <div className="map-legend" aria-label="Risk level legend">
              {LEVELS.map((level) => (
                <span key={level} className="legend-item">
                  <span className="legend-swatch" style={{ background: riskColor(level) }} />
                  {LEVEL_LABELS[level]}
                </span>
              ))}
            </div>
          </div>

          <div className="map-layout">
            <div className="map-panel card">
              <div className="map-canvas-wrap">
                <div ref={mapEl} className="map-canvas" aria-label="Interactive risk map of Chennai road segments" />
                {hotspotsLoading && <div className="map-loading">Updating hotspots…</div>}
                <div className="map-hint">
                  <Icon name="info" size={14} />
                  <span>OSM base map · segments, hotspots and privacy-rounded incidents are synthetic demo data</span>
                </div>
              </div>
              <div className="map-controls">
                <label className="control-inline">
                  <span>Hotspot window</span>
                  <select className="select select-sm" value={hotspotDays} onChange={(e) => setHotspotDays(Number(e.target.value))}>
                    <option value={30}>Last 30 days</option>
                    <option value={45}>Last 45 days</option>
                    <option value={90}>Last 90 days</option>
                  </select>
                </label>
                <label className="control-inline">
                  <span>Cluster radius</span>
                  <select className="select select-sm" value={hotspotEps} onChange={(e) => setHotspotEps(Number(e.target.value))}>
                    <option value={0.15}>0.15 km (tight)</option>
                    <option value={0.25}>0.25 km (default)</option>
                    <option value={0.5}>0.50 km (wide)</option>
                  </select>
                </label>
                <span className="muted small">{hotspots ? `${hotspots.items.length} hotspot${hotspots.items.length === 1 ? '' : 's'} found` : ''}</span>
              </div>
            </div>

            <div className="map-side">
              {selected ? (
                <Card
                  title={`${selected.code} · ${selected.name}`}
                  subtitle={`${selected.road_type.replace(/_/g, ' ')} · ${selected.district} · ${selected.length_km} km · ${selected.lanes} lanes · limit ${selected.speed_limit_kmh} km/h`}
                  actions={<Badge tone={trendTone}>{selected.risk.trend}</Badge>}
                >
                  <div className="segment-score-row">
                    <ScoreRing score={selected.risk.score} level={selected.risk.level} size={118} stroke={10} />
                    <div className="segment-score-copy">
                      <p>{selected.risk.summary}</p>
                      <div className="chips">
                        <span className="chip">Confidence {Math.round(selected.risk.confidence * 100)}%</span>
                        <span className="chip">Heuristic {selected.risk.heuristic_score.toFixed(1)}</span>
                        <span className="chip">ML prior {selected.risk.ml_prior.toFixed(1)}</span>
                      </div>
                    </div>
                  </div>

                  <h3 className="mini-head">Why this score</h3>
                  <div className="factor-list">
                    {selected.risk.factors.map((factor) => (
                      <div className="factor" key={factor.key}>
                        <div className="factor-top">
                          <span className="factor-label">
                            {factor.label}
                            <span className="muted small"> · weight {Math.round(factor.weight * 100)}%</span>
                          </span>
                          <span className="factor-points">{factor.points.toFixed(1)} pts</span>
                        </div>
                        <Meter value={factor.normalized * 100} tone={selected.risk.level} label={`${factor.label} normalized pressure`} />
                        <div className="factor-explain">{factor.explanation}</div>
                      </div>
                    ))}
                  </div>

                  <details className="details">
                    <summary>Methodology & disclaimer</summary>
                    <p className="muted small">{selected.risk.methodology}</p>
                    <p className="muted small">
                      {selected.risk.disclaimer} Model {selected.risk.model_version} · computed {fmtDateTime(selected.risk.computed_at)}.
                    </p>
                    {selected.risk.previous_score !== null && selected.risk.previous_score !== undefined && (
                      <p className="muted small">Previous score: {selected.risk.previous_score.toFixed(1)}</p>
                    )}
                  </details>

                  <div className="forecast-box">
                    <div className="forecast-head">
                      <div>
                        <h3 className="mini-head">7–14 day outlook</h3>
                        <span className="muted small">Linear trend on recent snapshots, with uncertainty band. Indicative only.</span>
                      </div>
                      <select className="select select-sm" value={forecastHorizon} onChange={(e) => setForecastHorizon(Number(e.target.value))} aria-label="Forecast horizon">
                        <option value={7}>7 days</option>
                        <option value={10}>10 days</option>
                        <option value={14}>14 days</option>
                      </select>
                    </div>
                    {forecastLoading ? (
                      <div className="muted small">Forecasting…</div>
                    ) : forecast ? (
                      <>
                        <div className="forecast-metrics">
                          <span>
                            Trend <strong>{forecast.trend_per_day >= 0 ? '+' : ''}{forecast.trend_per_day.toFixed(2)}</strong> / day ({forecast.trend_direction})
                          </span>
                          <span>
                            Day {forecast.horizon_days}: <strong>{forecast.forecast.length ? forecast.forecast[forecast.forecast.length - 1].predicted.toFixed(1) : '—'}</strong>
                          </span>
                        </div>
                        <Sparkline
                          points={[...forecast.history.map((point) => point.score), ...forecast.forecast.map((point) => point.predicted)]}
                          color={riskColor(forecast.current_level)}
                          width={340}
                          height={56}
                        />
                        <p className="muted small">{forecast.method}. Confidence {Math.round(forecast.confidence * 100)}%. {forecast.disclaimer}</p>
                      </>
                    ) : (
                      <div className="muted small">Forecast unavailable for this segment.</div>
                    )}
                  </div>
                </Card>
              ) : (
                <Card title="Select a segment">
                  <EmptyState icon="map" title="No segment selected" hint="Pick a corridor on the map to inspect its score factors and outlook." />
                </Card>
              )}

              {focusedHotspot && (
                <Card
                  title="Hotspot focus"
                  subtitle="DBSCAN-style spatial cluster of community reports"
                  actions={
                    <button type="button" className="icon-btn" aria-label="Close hotspot focus" onClick={() => setFocusedHotspot(null)}>
                      <Icon name="close" size={16} />
                    </button>
                  }
                >
                  <div className="hotspot-focus">
                    <div className="row between">
                      <strong>{focusedHotspot.label}</strong>
                      <Badge tone={focusedHotspot.level}>{LEVEL_LABELS[focusedHotspot.level] ?? focusedHotspot.level}</Badge>
                    </div>
                    <p className="muted small">{focusedHotspot.disclaimer}</p>
                    <div className="snapshot-facts">
                      <div>
                        <span className="fact-value">{focusedHotspot.report_count}</span>
                        <span className="fact-label">reports</span>
                      </div>
                      <div>
                        <span className="fact-value">{focusedHotspot.radius_m.toFixed(0)} m</span>
                        <span className="fact-label">radius</span>
                      </div>
                      <div>
                        <span className="fact-value">{focusedHotspot.confidence.toFixed(2)}</span>
                        <span className="fact-label">confidence</span>
                      </div>
                    </div>
                    <div className="chips">
                      <span className="chip">{focusedHotspot.hazard_count} hazards</span>
                      <span className="chip">{focusedHotspot.near_miss_count} near-misses</span>
                      <span className="chip">dominant: {focusedHotspot.dominant_type.replace(/_/g, ' ')}</span>
                    </div>
                  </div>
                </Card>
              )}
            </div>
          </div>

          <Card
            title="Reported hotspots"
            subtitle={hotspots ? `Top clusters from the last ${hotspotDays} days (radius ${hotspotEps} km). Click to locate on the map.` : 'Loading hotspots…'}
            actions={
              <Button size="sm" variant="ghost" icon="refresh" loading={hotspotsLoading} onClick={() => void loadHotspots(hotspotDays, hotspotEps)}>
                Refresh
              </Button>
            }
          >
            {hotspots && hotspots.items.length === 0 ? (
              <EmptyState icon="target" title="No hotspots in this window" hint="Try a longer window or wider cluster radius, or add reports to build evidence." />
            ) : (
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th>Hotspot</th>
                      <th>Reports</th>
                      <th>Mix</th>
                      <th>Hotspot risk</th>
                      <th>Last report</th>
                      <th />
                    </tr>
                  </thead>
                  <tbody>
                    {hotspots?.items.map((spot) => (
                      <tr key={spot.cluster_id} className={focusedHotspot?.cluster_id === spot.cluster_id ? 'row-focus' : ''}>
                        <td>
                          <strong>{spot.label}</strong>
                          <div className="muted small mono">
                            {spot.centroid_lat.toFixed(3)}, {spot.centroid_lon.toFixed(3)} · radius {spot.radius_m.toFixed(0)} m
                          </div>
                        </td>
                        <td>{spot.report_count}</td>
                        <td className="small">
                          {spot.hazard_count} hazards · {spot.near_miss_count} near-misses
                          <div className="muted">dominant: {spot.dominant_type.replace(/_/g, ' ')}</div>
                        </td>
                        <td>
                          <strong>{spot.risk_score.toFixed(1)}</strong> <Badge tone={spot.level}>{LEVEL_LABELS[spot.level] ?? spot.level}</Badge>
                        </td>
                        <td className="small">{spot.last_reported ? fmtDateTime(spot.last_reported) : '—'}</td>
                        <td>
                          <Button
                            size="sm"
                            variant="secondary"
                            onClick={() => {
                              setFocusedHotspot(spot)
                              const near = segments ? nearestSegment(segments.items, spot.centroid_lat, spot.centroid_lon) : null
                              if (near) chooseSegment(near.code)
                              mapRef.current?.panTo([spot.centroid_lat, spot.centroid_lon], { animate: true })
                            }}
                          >
                            Locate
                          </Button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            {hotspots && <p className="muted small formula-note">{hotspots.disclaimer}</p>}
          </Card>

          <div className="callout callout-neutral">
            <Icon name="shield" size={18} />
            <div>
              <strong>Incident layer privacy</strong>
              <p>
                Incidents shown on this map are rounded to ~3 decimal places (about 110 m) before they leave the server, and exact
                locations are never returned by the map endpoint. {incidentPoints ? `${incidentPoints.total} incident${incidentPoints.total === 1 ? '' : 's'} in the last 90 days.` : ''}
              </p>
            </div>
          </div>
        </>
      )}
    </div>
  )
}
