export class ApiError extends Error {
  constructor(message, status, data) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.data = data;
  }
}

async function request(path, options = {}) {
  const headers = { Accept: 'application/json', ...(options.headers || {}) };
  let body;
  if (options.body !== undefined) {
    headers['Content-Type'] = 'application/json';
    body = JSON.stringify(options.body);
  }
  const response = await fetch(path, {
    ...options,
    headers,
    body,
    credentials: 'same-origin',
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new ApiError(
      data.pesan || 'Permintaan gagal. Silakan coba lagi.',
      response.status,
      data,
    );
  }
  return data;
}

export const api = {
  health: () => request('/api/health'),
  me: () => request('/api/auth/me'),
  login: (email, password) => request('/api/auth/login', {
    method: 'POST',
    body: { email, password },
  }),
  register: (email, password, nama) => request('/api/auth/register', {
    method: 'POST',
    body: { email, password, nama },
  }),
  logout: () => request('/api/auth/logout', { method: 'POST' }),
  chat: (payload, signal) => request('/api/chat', {
    method: 'POST',
    body: payload,
    signal,
  }),
  conversations: () => request('/api/conversations'),
  conversation: (id) => request(`/api/conversations/${encodeURIComponent(id)}`),
  deleteConversation: (id) => request(`/api/conversations/${encodeURIComponent(id)}`, {
    method: 'DELETE',
  }),
  resetSession: (sessionId) => request('/api/session/reset', {
    method: 'POST',
    body: { session_id: sessionId },
  }),
};
