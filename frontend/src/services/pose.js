import { FilesetResolver, PoseLandmarker } from '@mediapipe/tasks-vision'

// Without a real GPU the "GPU" delegate is far slower than plain CPU.
function hasHardwareGpu() {
  const gl = document.createElement('canvas').getContext('webgl2')
  if (!gl) return false
  const info = gl.getExtension('WEBGL_debug_renderer_info')
  const name = info ? gl.getParameter(info.UNMASKED_RENDERER_WEBGL) : ''
  return !/swiftshader|llvmpipe|software/i.test(name)
}

// Runs in the browser: camera frames never leave the device.
export async function createPoseLandmarker(variant = 'full') {
  const res = await fetch(`/models/pose_landmarker_${variant}.task`)
  if (!res.ok) throw new Error('The pose model is not installed on the server. See README.')
  const model = new Uint8Array(await res.arrayBuffer())
  const files = await FilesetResolver.forVisionTasks('/mediapipe')
  const make = (delegate) => PoseLandmarker.createFromOptions(files, {
    baseOptions: { modelAssetBuffer: model.slice(), delegate },
    runningMode: 'VIDEO',
    numPoses: 1,
  })
  if (!hasHardwareGpu()) return make('CPU')
  try {
    return await make('GPU')
  } catch {
    return make('CPU')
  }
}
