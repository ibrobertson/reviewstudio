import type { DetailedHTMLProps, HTMLAttributes } from 'react'

export interface ModelViewerElement extends HTMLElement {
  toDataURL: (type?: string, encoderOptions?: number) => string
  resetTurntableRotation?: () => void
  cameraOrbit?: string
  exposure?: number
  // Animation API (glTF clips stored in the GLB)
  readonly availableAnimations?: string[]
  animationName?: string | null
  readonly paused?: boolean
  currentTime?: number
  readonly duration?: number
  play?: (options?: { repetitions?: number; pingpong?: boolean }) => void
  pause?: () => void
}

declare module 'react' {
  namespace JSX {
    interface IntrinsicElements {
      'model-viewer': DetailedHTMLProps<HTMLAttributes<ModelViewerElement>, ModelViewerElement> & {
        src?: string
        alt?: string
        'camera-controls'?: boolean
        'auto-rotate'?: boolean
        'auto-rotate-delay'?: string | number
        'rotation-per-second'?: string
        autoplay?: boolean
        'animation-name'?: string
        'shadow-intensity'?: string
        exposure?: string | number
        'environment-image'?: string
        'interaction-prompt'?: string
        style?: React.CSSProperties
      }
    }
  }
}
