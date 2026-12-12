import { supabase } from './supabase.js';
const API_ROOT = import.meta.env.VITE_API_ROOT || '';

async function request(path, options = {}) {
  const { data: { session } = {} } = supabase ? await supabase.auth.getSession() : {};
  const response = await fetch(`${API_ROOT}${path}`, {
    ...options,
    headers: {
      ...(options.body instanceof FormData ? {} : { 'Content-Type': 'application/json' }),
      ...(session?.access_token ? { Authorization: `Bearer ${session.access_token}` } : {}),
      ...(localStorage.getItem('elise-active-organization-id')
        ? { 'X-Organization-ID': localStorage.getItem('elise-active-organization-id') }
        : {}),
      ...(options.headers || {}),
    },
  });

  const contentType = response.headers.get('content-type') || '';
  const payload = contentType.includes('application/json')
    ? await response.json()
    : await response.text();

  if (!response.ok) {
    const message = typeof payload === 'object'
      ? payload.detail || payload.message || `Request failed (${response.status})`
      : payload || `Request failed (${response.status})`;
    throw new Error(message);
  }
  return payload;
}

export const api = {
  get: (path) => request(path),
  post: (path, body) => request(path, { method: 'POST', body: JSON.stringify(body) }),
  patch: (path, body) => request(path, { method: 'PATCH', body: JSON.stringify(body) }),
  upload: (path, formData) => request(path, { method: 'POST', body: formData }),
  organizations: () => request('/api/v1/organizations'),
  dashboard: () => request('/api/v1/crm/dashboard'),
  leads: (params = '') => request(`/api/v1/crm/leads${params}`),
  properties: () => request('/api/v1/crm/properties'),
  publicProperties: () => request(`/api/v1/public/properties?organization_slug=${encodeURIComponent(import.meta.env.VITE_ORGANIZATION_SLUG || 'elise-demo')}`),
  appointments: () => request('/api/v1/crm/appointments'),
  tasks: () => request('/api/v1/crm/tasks'),
  conversations: () => request('/api/v1/crm/conversations?limit=100'),
  conversationHistory: (id) => request(`/api/v1/conversations/${encodeURIComponent(id)}/history`),
  integrations: () => request('/api/v1/integrations/status'),
  health: () => request('/health'),
  lead: (id) => request(`/api/v1/crm/leads/${encodeURIComponent(id)}`),
};

export function getIdentity() {
  try {
    return JSON.parse(localStorage.getItem('elise-customer-identity') || '{}');
  } catch {
    return {};
  }
}

export function saveIdentity(data) {
  const current = getIdentity();
  const next = { ...current, ...data };
  localStorage.setItem('elise-customer-identity', JSON.stringify(next));
  return next;
}

export function voiceAudioUrl(audioId) {
  return `${API_ROOT}/api/v1/voice/audio/${encodeURIComponent(audioId)}`;
}
