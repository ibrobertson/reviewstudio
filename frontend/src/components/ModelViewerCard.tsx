import { useEffect, useRef, useState } from 'react'
import { Box, Camera, Clapperboard, Download, Pause, Play, RotateCcw, Sun } from 'lucide-react'
import type { MediaItem } from '../types'
import type { ModelViewerElement } from '../model-viewer'
import {
  TURNTABLE_RESUME_MS,
  TURNTABLE_SPEED,
  loadModelViewer,
  readAutoRotatePref,
  saveAutoRotatePref,
} from '../modelViewer'

interface ModelViewerCardProps {
  media: MediaItem
  onCaptureRedline: (dataUrl: string, media: MediaItem) => void
}

export function ModelViewerCard({ media, onCaptureRedline }: ModelViewerCardProps) {
  const viewerRef = useRef<ModelViewerElement>(null)
  const [loadErr, setLoadErr] = useState('')
  const [captureErr, setCaptureErr] = useState('')

  useEffect(() => {
    let active = true
    setLoadErr('')
    loadModelViewer().catch(() => {
      if (active) setLoadErr('Could not load the 3D viewer. You can still download the model.')
    })
    return () => {
      active = false
    }
  }, [])
  const [autoRotate, setAutoRotate] = useState(readAutoRotatePref)
  const [clips, setClips] = useState<string[]>([])
  const [clip, setClip] = useState('')
  const [playing, setPlaying] = useState(false)

  const toggleAutoRotate = (on: boolean) => {
    setAutoRotate(on)
    saveAutoRotatePref(on)
  }

  // Read the animation clips stored in the GLB once it has loaded, and follow
  // play/pause so the button always shows the real state.
  useEffect(() => {
    const el = viewerRef.current
    if (!el || loadErr) return
    setClips([])
    setClip('')
    setPlaying(false)
    const onLoad = () => {
      const names = el.availableAnimations ?? []
      setClips(names)
      setClip(names[0] ?? '')
    }
    const onPlay = () => setPlaying(true)
    const onPause = () => setPlaying(false)
    el.addEventListener('load', onLoad)
    el.addEventListener('play', onPlay)
    el.addEventListener('pause', onPause)
    return () => {
      el.removeEventListener('load', onLoad)
      el.removeEventListener('play', onPlay)
      el.removeEventListener('pause', onPause)
    }
  }, [media.url, loadErr])

  const togglePlay = () => {
    const el = viewerRef.current
    if (!el) return
    if (el.paused) el.play?.()
    else el.pause?.()
  }

  const restartClip = () => {
    const el = viewerRef.current
    if (!el) return
    el.currentTime = 0
    if (el.paused) el.play?.()
  }

  const chooseClip = (name: string) => {
    setClip(name)
    const el = viewerRef.current
    if (!el) return
    el.animationName = name
    el.currentTime = 0
    el.play?.()
  }
  const [exposure, setExposure] = useState(1.1)
  const [bg, setBg] = useState<'#141517' | '#6e7278' | '#f0ede7'>('#141517')

  const captureAngle = () => {
    setCaptureErr('')
    const el = viewerRef.current
    if (!el || typeof el.toDataURL !== 'function') {
      setCaptureErr('3D viewer is still loading — try again in a moment.')
      return
    }
    try {
      const dataUrl = el.toDataURL('image/png')
      onCaptureRedline(dataUrl, media)
    } catch {
      setCaptureErr('Could not capture this 3D angle yet — wait for the model to finish rendering.')
    }
  }

  return (
    <div className="model-card">
      <div className="model-card-bar">
        <Box size={15} color="var(--blue)" />
        <strong>{media.caption || media.filename}</strong>
        <span className="muted mono" style={{ fontSize: 11 }}>{media.filename}</span>
        <div style={{ marginLeft: 'auto', display: 'flex', gap: 6, alignItems: 'center' }}>
          <label className="model-toggle" title="Slowly turn the model so every side comes round. Drag to look yourself; it carries on turning a moment later.">
            <input type="checkbox" checked={autoRotate} onChange={(e) => toggleAutoRotate(e.target.checked)} />
            Auto-rotate
          </label>
          <button
            type="button"
            className="btn sm"
            onClick={() => setExposure((e) => (e > 1.5 ? 0.7 : +(e + 0.4).toFixed(1)))}
            title="Cycle lighting exposure"
          >
            <Sun size={12} /> {exposure}x
          </button>
          <select
            aria-label="3D background"
            value={bg}
            onChange={(e) => setBg(e.target.value as '#141517' | '#6e7278' | '#f0ede7')}
            style={{ height: 26, padding: '0 6px', fontSize: 11 }}
          >
            <option value="#141517">Dark</option>
            <option value="#6e7278">Gray</option>
            <option value="#f0ede7">Light</option>
          </select>
          <button type="button" className="btn sm amber" onClick={captureAngle} title="Snapshot current 3D angle and draw redlines">
            <Camera size={12} /> Redline Angle
          </button>
          <a className="btn ghost sm" href={media.url} download={media.filename} title="Download 3D file">
            <Download size={12} />
          </a>
        </div>
      </div>
      {captureErr && (
        <div role="alert" style={{ padding: '6px 12px', fontSize: 12, color: 'var(--amber)' }}>
          {captureErr}
        </div>
      )}
      {clips.length > 0 && (
        <div className="model-anim-bar">
          <Clapperboard size={13} color="var(--blue)" />
          <span className="muted">{clips.length === 1 ? 'Animation' : `${clips.length} animations`}</span>
          <button type="button" className="btn sm" onClick={togglePlay} title={playing ? 'Pause animation' : 'Play animation'}>
            {playing ? <Pause size={12} /> : <Play size={12} />} {playing ? 'Pause' : 'Play'}
          </button>
          <button type="button" className="btn ghost sm" onClick={restartClip} title="Play from the start">
            <RotateCcw size={12} />
          </button>
          {clips.length > 1 ? (
            <select
              aria-label="Animation clip"
              value={clip}
              onChange={(e) => chooseClip(e.target.value)}
              style={{ height: 26, padding: '0 6px', fontSize: 11, maxWidth: 220 }}
            >
              {clips.map((name) => (
                <option key={name} value={name}>{name}</option>
              ))}
            </select>
          ) : (
            <span className="mono" style={{ fontSize: 11 }}>{clips[0]}</span>
          )}
        </div>
      )}
      <div className="model-stage" style={{ background: bg }}>
        {loadErr ? (
          <div style={{ padding: 24, textAlign: 'center', color: 'var(--text-muted)' }}>
            {loadErr}
          </div>
        ) : (
          <model-viewer
            ref={viewerRef}
            src={media.url}
            alt={media.caption || media.filename}
            camera-controls
            auto-rotate={autoRotate || undefined}
            rotation-per-second={TURNTABLE_SPEED}
            auto-rotate-delay={TURNTABLE_RESUME_MS}
            autoplay
            shadow-intensity="0.8"
            exposure={exposure}
            style={{ width: '100%', height: '380px' }}
          />
        )}
      </div>
    </div>
  )
}
