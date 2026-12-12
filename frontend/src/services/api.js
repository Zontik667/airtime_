async function request(url, { method = 'GET', body } = {}) {
  let res
  try {
    res = await fetch(url, {
      method,
      headers: body ? { 'Content-Type': 'application/json' } : undefined,
      body: body ? JSON.stringify(body) : undefined,
    })
  } catch {
    throw new Error('Cannot reach the server. Is the backend running?')
  }
  const data = await res.json().catch(() => null)
  if (!res.ok) {
    const detail = data?.detail
    const msg = Array.isArray(detail)
      ? detail.map((d) => `${d.loc.at(-1)}: ${d.msg}`).join('; ')
      : detail
    throw Object.assign(new Error(msg || `Request failed (${res.status})`), { status: res.status })
  }
  return data
}

export const api = {
  get: (u) => request(u),
  post: (u, body) => request(u, { method: 'POST', body: body ?? {} }),
  del: (u, body) => request(u, { method: 'DELETE', body }),
  upload(file, captureFps, onProgress) {
    return new Promise((resolve, reject) => {
      const form = new FormData()
      form.append('file', file)
      if (captureFps) form.append('capture_fps', captureFps)
      const xhr = new XMLHttpRequest()
      xhr.open('POST', '/api/videos')
      xhr.upload.onprogress = (e) => e.lengthComputable && onProgress(e.loaded / e.total)
      xhr.onload = () => {
        let data = null
        try { data = JSON.parse(xhr.responseText) } catch { /* not JSON */ }
        if (xhr.status < 300 && data) resolve(data)
        else reject(new Error(data?.detail || `Upload failed (${xhr.status})`))
      }
      xhr.onerror = () => reject(new Error('Upload failed. Check the connection to the server.'))
      xhr.send(form)
    })
  },
}

export const fmtMs = (v) => (v == null ? '—' : Math.round(v))
export const fmtCm = (v) => (v == null ? '—' : v.toFixed(1))
export const fmtDate = (iso) =>
  new Date(iso).toLocaleString('en-GB', { dateStyle: 'medium', timeStyle: 'short' })
export const localDay = (iso) => {
  const d = new Date(iso)
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}
