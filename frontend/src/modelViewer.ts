// @google/model-viewer (with three.js) is most of the app's JavaScript, so it is
// loaded only when a 3D model is first shown, not with every page.
let loading: Promise<unknown> | null = null

export function loadModelViewer(): Promise<unknown> {
  if (!loading) {
    loading = import('@google/model-viewer').catch((err) => {
      // Clear cached rejection so subsequent renders can retry after transient failures
      loading = null
      throw err
    })
  }
  return loading
}

// Turntable speed for 3D reviews: slow enough to study the model while it turns.
// model-viewer's own default is about 32deg per second.
export const TURNTABLE_SPEED = '12deg'

// After a reviewer drags the model, the turntable picks up again after this pause.
export const TURNTABLE_RESUME_MS = 2500

const AUTO_ROTATE_KEY = 'rs_model_autorotate'

// Auto-rotate is on unless the reviewer unchecks it; the choice is remembered
// on this browser for every 3D model.
export function readAutoRotatePref(): boolean {
  try {
    return window.localStorage.getItem(AUTO_ROTATE_KEY) !== 'off'
  } catch {
    return true
  }
}

export function saveAutoRotatePref(on: boolean): void {
  try {
    window.localStorage.setItem(AUTO_ROTATE_KEY, on ? 'on' : 'off')
  } catch {
    // Private browsing or storage disabled: the choice lasts for this page only.
  }
}
