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

let onSessionExpired = () => {};

export function setSessionExpiredHandler(handler) {
  onSessionExpired = handler;
}

// Returns the response if it succeeded and throws a readable error if not.
async function send(path, options = {}) {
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

  // The session expired, or the user logged out in another tab: log out here
  // too, which leads to the log-in page. At log-in it is a wrong password.
  if (response.status === 401 && path !== '/auth/login') {
    // Another tab may have logged in again since this request was sent.
    if (getStoredToken() === token) {
      setStoredToken(null);
    }
    onSessionExpired();
  }

  if (!response.ok) {
    const data = await response.json().catch(() => null);
    const message = data?.detail
      ? formatErrorDetail(data.detail)
      : response.status >= 500
        ? 'Cannot reach the backend server. Make sure FastAPI is running on port 8000.'
        : `Request failed with status ${response.status}`;
    const error = new Error(message);
    error.status = response.status;
    throw error;
  }

  return response;
}

async function request(path, options) {
  const response = await send(path, options);
  if (response.status === 204) {
    return null;
  }
  return response.json().catch(() => null);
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

export function updateProfileRequest(profile) {
  return request('/auth/me', {
    method: 'PATCH',
    body: JSON.stringify(profile),
  });
}

export function deleteAccountRequest() {
  return request('/auth/me', {
    method: 'DELETE',
  });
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

export function regeneratePasscodeRequest(groupId) {
  return request(`/groups/${groupId}/passcode`, {
    method: 'POST',
  });
}

export function listGroupMembersRequest(groupId) {
  return request(`/groups/${groupId}/members`);
}

export function setMemberRoleRequest(groupId, userId, role) {
  return request(`/groups/${groupId}/members/${userId}`, {
    method: 'PATCH',
    body: JSON.stringify({ role }),
  });
}

export function setGroupMutedRequest(groupId, muted) {
  return request(`/groups/${groupId}/membership`, {
    method: 'PATCH',
    body: JSON.stringify({ muted }),
  });
}

export function setGroupCalendarSyncRequest(groupId, calendarSync) {
  return request(`/groups/${groupId}/membership`, {
    method: 'PATCH',
    body: JSON.stringify({ calendar_sync: calendarSync }),
  });
}

export function leaveGroupRequest(groupId) {
  return request(`/groups/${groupId}/membership`, {
    method: 'DELETE',
  });
}

export function listEventsRequest({ period, groupId }) {
  const params = new URLSearchParams({ period });
  if (groupId) {
    params.set('group_id', groupId);
  }
  return request(`/events?${params}`);
}

export async function getEventRequest(eventId) {
  // The id comes from the address bar, so it can be anything.
  if (!/^\d{1,15}$/.test(eventId)) {
    throw new Error('Event not found');
  }
  return request(`/events/${eventId}`);
}

// FR-21: saves the event's .ics file. A plain link cannot send the token.
export async function downloadEventIcsRequest(eventId) {
  await downloadIcs(`/events/${eventId}.ics`, `event-${eventId}.ics`);
}

export async function downloadGroupIcsRequest(groupId) {
  await downloadIcs(`/groups/${groupId}/events.ics`, `group-${groupId}.ics`);
}

async function downloadIcs(path, filename) {
  const response = await send(path);
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  link.click();
  // Safari still needs the URL for a moment after the click.
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function createEventRequest(groupId, event) {
  return request(`/groups/${groupId}/events`, {
    method: 'POST',
    body: JSON.stringify(event),
  });
}

export function updateEventRequest(eventId, changes) {
  return request(`/events/${eventId}`, {
    method: 'PATCH',
    body: JSON.stringify(changes),
  });
}

export function cancelEventRequest(eventId, reason, scope) {
  return request(`/events/${eventId}/cancel`, {
    method: 'POST',
    body: JSON.stringify({ reason: reason || null, scope }),
  });
}
