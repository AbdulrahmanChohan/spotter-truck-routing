import { useEffect } from 'react'
import { useMap } from 'react-leaflet'
import L from 'leaflet'

import type { Checkpoint } from '../types/routing'

export interface HeatmapPoint {
  lat: number
  lng: number
  score: number
}

function heatGradientStops(score: number): [string, string] {
  if (score >= 90) return ['rgba(127, 29, 29, 0.55)', 'rgba(127, 29, 29, 0)']
  if (score >= 75) return ['rgba(220, 38, 38, 0.48)', 'rgba(220, 38, 38, 0)']
  if (score >= 50) return ['rgba(234, 88, 12, 0.42)', 'rgba(234, 88, 12, 0)']
  if (score >= 25) return ['rgba(217, 119, 6, 0.34)', 'rgba(217, 119, 6, 0)']
  return ['rgba(22, 163, 74, 0.26)', 'rgba(22, 163, 74, 0)']
}

class CanvasWeatherHeatLayer extends L.Layer {
  private canvas: HTMLCanvasElement | null = null
  private points: HeatmapPoint[] = []

  constructor(points: HeatmapPoint[]) {
    super()
    this.points = points
  }

  setPoints(points: HeatmapPoint[]) {
    this.points = points
    this.redraw()
  }

  onAdd(map: L.Map): this {
    const canvas = L.DomUtil.create('canvas', 'leaflet-weather-heatmap-layer')
    canvas.style.position = 'absolute'
    canvas.style.top = '0'
    canvas.style.left = '0'
    canvas.style.pointerEvents = 'none'
    canvas.style.zIndex = '250'
    this.canvas = canvas

    map.getPanes().overlayPane.appendChild(canvas)
    map.on('moveend zoomend resize', this.redraw, this)
    this.redraw()
    return this
  }

  onRemove(map: L.Map): this {
    map.off('moveend zoomend resize', this.redraw, this)
    if (this.canvas && this.canvas.parentNode) {
      this.canvas.parentNode.removeChild(this.canvas)
    }
    this.canvas = null
    return this
  }

  private redraw = () => {
    const map = this._map
    const canvas = this.canvas
    if (!map || !canvas) return

    const size = map.getSize()
    const topLeft = map.containerPointToLayerPoint([0, 0])
    L.DomUtil.setPosition(canvas, topLeft)

    canvas.width = size.x
    canvas.height = size.y

    const ctx = canvas.getContext('2d')
    if (!ctx) return
    ctx.clearRect(0, 0, canvas.width, canvas.height)

    const zoom = map.getZoom()
    const baseRadius = Math.max(22, Math.min(54, zoom * 5.2))

    for (const pt of this.points) {
      const containerPt = map.latLngToContainerPoint([pt.lat, pt.lng])
      if (
        containerPt.x < -baseRadius ||
        containerPt.y < -baseRadius ||
        containerPt.x > size.x + baseRadius ||
        containerPt.y > size.y + baseRadius
      ) {
        continue
      }

      const radius = baseRadius * (0.75 + (pt.score / 100) * 0.65)
      const [innerColor, outerColor] = heatGradientStops(pt.score)
      const gradient = ctx.createRadialGradient(
        containerPt.x,
        containerPt.y,
        2,
        containerPt.x,
        containerPt.y,
        radius
      )
      gradient.addColorStop(0, innerColor)
      gradient.addColorStop(1, outerColor)

      ctx.fillStyle = gradient
      ctx.beginPath()
      ctx.arc(containerPt.x, containerPt.y, radius, 0, Math.PI * 2)
      ctx.fill()
    }
  }
}

interface WeatherHeatmapLayerProps {
  checkpoints: Checkpoint[]
  visible: boolean
}

export function WeatherHeatmapLayer({ checkpoints, visible }: WeatherHeatmapLayerProps) {
  const map = useMap()

  useEffect(() => {
    if (!visible) return

    // Only render known weather checkpoints on the heatmap (never paint Unknown as green/safe)
    const heatPoints: HeatmapPoint[] = checkpoints
      .filter((cp) => cp.weather.status === 'AVAILABLE' && cp.risk.overall_score !== null)
      .map((cp) => ({
        lat: cp.lat,
        lng: cp.lng,
        score: cp.risk.overall_score as number,
      }))

    const layer = new CanvasWeatherHeatLayer(heatPoints)
    layer.addTo(map)
    return () => {
      map.removeLayer(layer)
    }
  }, [map, checkpoints, visible])

  return null
}
