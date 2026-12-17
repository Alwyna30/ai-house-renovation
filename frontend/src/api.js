export const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000'
).replace(/\/+$/, '')

export function resolveMediaUrl(path) {
  if (!path) return ''
  if (/^https?:\/\//i.test(path)) return path
  return `${API_BASE_URL}${path.startsWith('/') ? '' : '/'}${path}`
}

export function formatInr(amount) {
  if (amount === null || amount === undefined || Number.isNaN(Number(amount))) {
    return '₹0'
  }
  return new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: 'INR',
    maximumFractionDigits: 0,
  }).format(Number(amount))
}

async function requestJson(path, options = {}) {
  const response = await fetch(`${API_BASE_URL}${path}`, options)
  if (!response.ok) {
    let message = `Request failed (${response.status})`
    try {
      const payload = await response.json()
      if (payload?.detail) {
        message = typeof payload.detail === 'string'
          ? payload.detail
          : JSON.stringify(payload.detail)
      }
    } catch {
      // Keep default status message when body is non-JSON
    }
    throw new Error(message)
  }
  if (response.status === 204) {
    return null
  }
  return response.json()
}

export function fetchCatalog() {
  return requestJson('/api/v1/catalog')
}

export function listProjects() {
  return requestJson('/api/v1/projects')
}

export function getProject(projectId) {
  return requestJson(`/api/v1/projects/${projectId}`)
}

export async function createProjectFromUpload({ file, projectName, referenceWidthFt }) {
  const formData = new FormData()
  formData.append('file', file)

  const uploaded = await requestJson('/api/v1/upload', {
    method: 'POST',
    body: formData,
  })

  return requestJson('/api/v1/projects', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      name: projectName?.trim() || undefined,
      image_id: uploaded.image_id,
      filename: uploaded.filename,
      original_filename: uploaded.original_filename,
      file_size: uploaded.file_size,
      dimensions: uploaded.dimensions,
      reference_width_ft: Number(referenceWidthFt) || 35,
    }),
  })
}

export function updateProject(projectId, body) {
  return requestJson(`/api/v1/projects/${projectId}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
}

export function deleteProject(projectId) {
  return requestJson(`/api/v1/projects/${projectId}`, {
    method: 'DELETE',
  })
}

export function analyzeProject(projectId) {
  return requestJson(`/api/v1/projects/${projectId}/analyze`, {
    method: 'POST',
  })
}

export function saveComponentMask(projectId, { component, maskPngBase64, enabled = true }) {
  return requestJson(`/api/v1/projects/${projectId}/masks`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      component,
      mask_png_base64: maskPngBase64,
      enabled,
    }),
  })
}

export function savePreferences(projectId, preferences) {
  return requestJson(`/api/v1/projects/${projectId}/preferences`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(preferences),
  })
}

export function generateRenovation(projectId, payload = {}) {
  return requestJson(`/api/v1/projects/${projectId}/generate`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
}

export function estimateCosts(projectId, payload = {}) {
  return requestJson(`/api/v1/projects/${projectId}/estimate`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
}

export function getReportDownloadUrl(projectId) {
  return `${API_BASE_URL}/api/v1/projects/${projectId}/report`
}
