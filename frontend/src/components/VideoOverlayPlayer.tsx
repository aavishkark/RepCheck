import React, { useEffect, useRef, useState } from 'react'
import { Pause, Play } from 'lucide-react'
import type { JobResult, TrackedFrame } from '../types'

interface Props {
  result: JobResult
  focusCriterion: string | null
  seekTarget: { frameIndex: number; nonce: number } | null
  onCalibrateBar: (x: number, y: number, frameIndex: number) => Promise<void>
  calibratingBusy: boolean
}

const OBSERVED_VIS = 0.65
const ESTIMATED_VIS = 0.35

function computeContainedRect(vw: number, vh: number, bw: number, bh: number) {
  if (!vw || !vh || !bw || !bh) return { ox: 0, oy: 0, dw: bw, dh: bh }
  const srcAspect = vw / vh
  const boxAspect = bw / bh
  if (srcAspect > boxAspect) {
    const dw = bw
    const dh = bw / srcAspect
    return { ox: 0, oy: (bh - dh) / 2, dw, dh }
  }
  const dh = bh
  const dw = bh * srcAspect
  return { ox: (bw - dw) / 2, oy: 0, dw, dh }
}

function findNearestFrame(frames: TrackedFrame[], t: number): TrackedFrame | null {
  if (!frames.length) return null
  let lo = 0
  let hi = frames.length - 1
  while (lo < hi) {
    const mid = (lo + hi) >> 1
    if (frames[mid].timestamp_sec < t) lo = mid + 1
    else hi = mid
  }
  if (
    lo > 0 &&
    Math.abs(frames[lo - 1].timestamp_sec - t) < Math.abs(frames[lo].timestamp_sec - t)
  ) {
    return frames[lo - 1]
  }
  return frames[lo]
}

export const VideoOverlayPlayer: React.FC<Props> = ({
  result,
  focusCriterion,
  seekTarget,
  onCalibrateBar,
  calibratingBusy,
}) => {
  const videoRef = useRef<HTMLVideoElement | null>(null)
  const canvasRef = useRef<HTMLCanvasElement | null>(null)
  const [isPlaying, setIsPlaying] = useState(false)
  const [currentFrameIdx, setCurrentFrameIdx] = useState(0)
  const [showOverlay, setShowOverlay] = useState(true)
  const [calibrateMode, setCalibrateMode] = useState(false)

  const side = result.analysis.dominant_side
  const frames = result.frames
  const barWeak = result.analysis.bar_tracking.avg_confidence < 0.45

  useEffect(() => {
    if (!seekTarget) return
    const v = videoRef.current
    const f = frames[seekTarget.frameIndex]
    if (!v || !f) return
    v.pause()
    setIsPlaying(false)
    v.currentTime = f.timestamp_sec
    setCurrentFrameIdx(f.frame_index)
  }, [seekTarget, frames])

  useEffect(() => {
    let rafId = 0
    const draw = () => {
      const video = videoRef.current
      const canvas = canvasRef.current
      if (!video || !canvas) return

      const box = canvas.getBoundingClientRect()
      const dpr = window.devicePixelRatio || 1
      const targetW = Math.round(box.width * dpr)
      const targetH = Math.round(box.height * dpr)
      if (canvas.width !== targetW || canvas.height !== targetH) {
        canvas.width = targetW
        canvas.height = targetH
      }
      const ctx = canvas.getContext('2d')
      if (!ctx) return
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
      ctx.clearRect(0, 0, box.width, box.height)

      if (!showOverlay && !calibrateMode) return

      const vw = video.videoWidth || result.video_info.src_width
      const vh = video.videoHeight || result.video_info.src_height
      const { ox, oy, dw, dh } = computeContainedRect(vw, vh, box.width, box.height)
      const px = (nx: number) => ox + nx * dw
      const py = (ny: number) => oy + ny * dh

      const frame = findNearestFrame(frames, video.currentTime)
      if (!frame) return
      if (frame.frame_index !== currentFrameIdx) {
        setCurrentFrameIdx(frame.frame_index)
      }

      const lms = frame.landmarks
      const jp = (name: string) => (lms && lms[name] ? lms[name] : null)
      const sh = jp(`${side}_shoulder`)
      const hp = jp(`${side}_hip`)
      const kn = jp(`${side}_knee`)
      const ak = jp(`${side}_ankle`)
      const hl = jp(`${side}_heel`)
      const ft = jp(`${side}_foot_index`)

      const focusDepth = focusCriterion === 'DEPTH-01'
      const focusBar = focusCriterion === 'BARPATH-01'
      const focusBack = focusCriterion === 'BACKANGLE-01' || focusCriterion === 'HIPDRIVE-01'

      // Midfoot plumb line
      if (hl && ft && Math.min(hl.v, ft.v) >= ESTIMATED_VIS) {
        const mx = px(0.5 * (hl.x + ft.x))
        const my = py(0.5 * (hl.y + ft.y))
        ctx.save()
        ctx.strokeStyle = focusBar ? '#60a5fa' : 'rgba(147, 197, 253, 0.65)'
        ctx.lineWidth = focusBar ? 2.4 : 1.5
        ctx.setLineDash([5, 5])
        ctx.beginPath()
        ctx.moveTo(mx, oy + 10)
        ctx.lineTo(mx, my)
        ctx.stroke()
        ctx.restore()
      }

      // Parallel plane at bottom frames (or when DEPTH-01 is focused)
      if (kn && kn.v >= ESTIMATED_VIS) {
        const isBottom = result.analysis.reps.some(
          (r) => Math.abs(r.bottom_frame - frame.frame_index) <= 1
        )
        if (focusDepth || isBottom) {
          const ky = py(kn.y)
          ctx.save()
          ctx.strokeStyle = focusDepth ? '#facc15' : 'rgba(250, 204, 21, 0.78)'
          ctx.lineWidth = focusDepth ? 2.4 : 1.6
          ctx.setLineDash([5, 4])
          ctx.beginPath()
          ctx.moveTo(ox + 12, ky)
          ctx.lineTo(ox + dw - 12, ky)
          ctx.stroke()
          ctx.restore()
        }
      }

      // Barbell path trail
      ctx.save()
      ctx.lineWidth = focusBar ? 3 : 2.1
      ctx.lineJoin = 'round'
      ctx.lineCap = 'round'
      let drawing = false
      ctx.beginPath()
      for (let i = 0; i <= frame.frame_index; i++) {
        const bp = frames[i].bar
        if (bp && bp.x !== null && bp.y !== null && bp.confidence >= 0.35) {
          const x = px(bp.x)
          const y = py(bp.y)
          if (!drawing) {
            ctx.moveTo(x, y)
            drawing = true
          } else {
            ctx.lineTo(x, y)
          }
        } else {
          drawing = false
        }
      }
      ctx.strokeStyle = '#3b82f6'
      ctx.stroke()

      const curBar = frame.bar
      if (curBar && curBar.x !== null && curBar.y !== null && curBar.confidence >= 0.25) {
        ctx.beginPath()
        ctx.arc(px(curBar.x), py(curBar.y), 6, 0, Math.PI * 2)
        ctx.fillStyle = curBar.confidence >= 0.6 ? 'rgba(59,130,246,0.92)' : 'rgba(245,158,11,0.55)'
        ctx.fill()
        ctx.strokeStyle = '#fff'
        ctx.lineWidth = 1.6
        ctx.stroke()
      }
      ctx.restore()

      // Skeleton
      const drawSeg = (
        a: { x: number; y: number; v: number } | null,
        b: { x: number; y: number; v: number } | null,
        color: string,
        width: number
      ) => {
        if (!a || !b || a.v < ESTIMATED_VIS || b.v < ESTIMATED_VIS) return
        const estimated = a.v < OBSERVED_VIS || b.v < OBSERVED_VIS
        ctx.save()
        ctx.strokeStyle = color
        ctx.lineWidth = width
        if (estimated) ctx.setLineDash([4, 4])
        ctx.beginPath()
        ctx.moveTo(px(a.x), py(a.y))
        ctx.lineTo(px(b.x), py(b.y))
        ctx.stroke()
        ctx.restore()
      }

      drawSeg(sh, hp, focusBack ? '#38bdf8' : 'rgba(255,255,255,0.9)', focusBack ? 3.4 : 2.1)
      drawSeg(hp, kn, focusDepth ? '#fde047' : 'rgba(255,255,255,0.85)', focusDepth ? 3 : 2.1)
      drawSeg(kn, ak, 'rgba(255,255,255,0.85)', 2.1)
      drawSeg(ak, hl, 'rgba(255,255,255,0.75)', 1.8)
      drawSeg(hl, ft, 'rgba(255,255,255,0.8)', 1.8)

      for (const pt of [sh, hp, kn, ak, hl, ft]) {
        if (!pt || pt.v < ESTIMATED_VIS) continue
        ctx.save()
        ctx.beginPath()
        ctx.arc(px(pt.x), py(pt.y), 4.2, 0, Math.PI * 2)
        if (pt.v >= OBSERVED_VIS) {
          ctx.fillStyle = '#22c55e'
          ctx.fill()
          ctx.strokeStyle = '#fff'
          ctx.lineWidth = 1.3
          ctx.stroke()
        } else {
          ctx.fillStyle = 'rgba(245,158,11,0.22)'
          ctx.fill()
          ctx.strokeStyle = '#f59e0b'
          ctx.lineWidth = 1.7
          ctx.setLineDash([2, 2])
          ctx.stroke()
        }
        ctx.restore()
      }

      // Timestamp HUD
      ctx.save()
      ctx.fillStyle = 'rgba(16,18,22,0.68)'
      ctx.fillRect(ox + 10, oy + 10, 106, 19)
      ctx.fillStyle = '#fff'
      ctx.font = '500 11px JetBrains Mono, monospace'
      ctx.fillText(`F${frame.frame_index} · ${frame.timestamp_sec.toFixed(2)}s`, ox + 16, oy + 23)
      ctx.restore()

      if (calibrateMode) {
        ctx.save()
        ctx.fillStyle = 'rgba(23, 25, 29, 0.88)'
        ctx.fillRect(ox + 10, oy + 36, Math.min(dw - 20, 236), 23)
        ctx.fillStyle = '#fff'
        ctx.font = '500 11.5px Inter, sans-serif'
        ctx.fillText('Click the center of the bar / plate', ox + 17, oy + 52)
        ctx.restore()
      }

      if (!video.paused && !video.ended) {
        rafId = requestAnimationFrame(draw)
      }
    }

    draw()
    const video = videoRef.current
    if (!video) return
    const onPlay = () => {
      setIsPlaying(true)
      rafId = requestAnimationFrame(draw)
    }
    const onPause = () => {
      setIsPlaying(false)
      draw()
    }
    video.addEventListener('play', onPlay)
    video.addEventListener('pause', onPause)
    video.addEventListener('ended', onPause)
    video.addEventListener('seeked', draw)
    video.addEventListener('loadedmetadata', draw)
    window.addEventListener('resize', draw)
    return () => {
      cancelAnimationFrame(rafId)
      video.removeEventListener('play', onPlay)
      video.removeEventListener('pause', onPause)
      video.removeEventListener('ended', onPause)
      video.removeEventListener('seeked', draw)
      video.removeEventListener('loadedmetadata', draw)
      window.removeEventListener('resize', draw)
    }
  }, [
    frames,
    side,
    showOverlay,
    focusCriterion,
    calibrateMode,
    currentFrameIdx,
    result.analysis.reps,
    result.video_info.src_height,
    result.video_info.src_width,
  ])

  const handleCanvasClick = async (e: React.MouseEvent<HTMLCanvasElement>) => {
    if (!calibrateMode || calibratingBusy) return
    const canvas = canvasRef.current
    const video = videoRef.current
    if (!canvas || !video) return
    const box = canvas.getBoundingClientRect()
    const { ox, oy, dw, dh } = computeContainedRect(
      video.videoWidth || result.video_info.src_width,
      video.videoHeight || result.video_info.src_height,
      box.width,
      box.height
    )
    const nx = (e.clientX - box.left - ox) / dw
    const ny = (e.clientY - box.top - oy) / dh
    if (nx < 0 || nx > 1 || ny < 0 || ny > 1) return
    setCalibrateMode(false)
    await onCalibrateBar(nx, ny, currentFrameIdx)
  }

  return (
    <div className="card video-card">
      <div className="video-stage">
        <video ref={videoRef} src={result.video_url} controls={!calibrateMode} playsInline />
        <canvas
          ref={canvasRef}
          className={`overlay-canvas ${calibrateMode ? 'calibrating' : ''}`}
          onClick={handleCanvasClick}
        />
      </div>

      <div className="video-controls">
        <button
          className="btn btn-sm"
          onClick={() => {
            const v = videoRef.current
            if (!v) return
            if (v.paused) v.play()
            else v.pause()
          }}
        >
          {isPlaying ? <Pause size={12} /> : <Play size={12} fill="currentColor" />}
          {isPlaying ? 'Pause' : 'Play'}
        </button>

        <div style={{ display: 'flex', gap: 12, alignItems: 'center' }}>
          <button className="link-btn" onClick={() => setShowOverlay((s) => !s)}>
            {showOverlay ? 'Hide markings' : 'Show markings'}
          </button>
          <button
            className={`link-btn ${barWeak ? 'warn' : ''}`}
            disabled={calibratingBusy}
            onClick={() => {
              videoRef.current?.pause()
              setCalibrateMode((m) => !m)
            }}
          >
            {calibratingBusy
              ? 'Updating…'
              : calibrateMode
                ? 'Cancel'
                : barWeak
                  ? 'Fix bar'
                  : 'Adjust bar'}
          </button>
        </div>
      </div>

      <div className="legend">
        <span className="legend-item">
          <span className="ldot obs" /> Observed
        </span>
        <span className="legend-item">
          <span className="ldot est" /> Estimated
        </span>
        <span className="legend-item">
          <span className="ldot bar" /> Bar path
        </span>
      </div>
    </div>
  )
}
