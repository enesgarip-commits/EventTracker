const API_BASE = '/api';
const TOKEN_KEY = 'eventtracker_token';

export function getStoredToken() {
  return localStorage.getItem(TOKEN_KEY);
}

export function setStoredToken(token) {
  if (token) {
    localStorage.setItem(TOKEN_KEY, token);
  } else {
    localStorage.removeItem(TOKEN_KEY);
  }
}

function formatErrorDetail(detail) {
  if (typeof detail === 'string') {
    return detail;
  }
  if (Array.isArray(detail)) {
    const parts = detail
      .map((item) => {
        if (typeof item === 'string') {
          return item;
        }
        const loc = Array.isArray(item?.loc)
          ? item.loc.filter((seg) => !['body', 'query', 'path'].includes(seg))
          : [];
        const field = loc.length > 0 ? loc.join('.') : '';
        const msg = item?.msg || 'Invalid value';
        return field ? `${field}: ${msg}` : msg;
      })
      .filter(Boolean);
    if (parts.length > 0) {
      return parts.join('; ');
    }
  }
  return 'Invalid request';
}

async function request(path, options = {}) {
  const token = getStoredToken();
  const headers = {
    'Content-Type': 'application/json',
    ...options.headers,
  };
  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }

  const response = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
  });

  if (response.status === 204) {
    return null;
  }

  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const message = data?.detail
      ? formatErrorDetail(data.detail)
      : response.status >= 500
        ? 'Cannot reach the backend server. Make sure FastAPI is running on port 8000.'
        : `Request failed with status ${response.status}`;
    const error = new Error(message);
    error.status = response.status;
    throw error;
  }

  return data;
}

export function loginRequest(email, password) {
  return request('/auth/login', {
    method: 'POST',
    body: JSON.stringify({ email, password }),
  });
}

export function signupRequest(name, email, password) {
  return request('/auth/signup', {
    method: 'POST',
    body: JSON.stringify({ name, email, password }),
  });
}

export function getMeRequest() {
  return request('/auth/me');
}

export function listGroupsRequest() {
  return request('/groups');
}

export function createGroupRequest(name) {
  return request('/groups', {
    method: 'POST',
    body: JSON.stringify({ name }),
  });
}

export function joinGroupRequest({ passcode, inviteToken }) {
  const body = passcode ? { passcode } : { invite_token: inviteToken };
  return request('/groups/join', {
    method: 'POST',
    body: JSON.stringify(body),
  });
}
