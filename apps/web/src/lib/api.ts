export const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://127.0.0.1:8000';

export function getCsrfToken(): string | null {
  if (typeof document === 'undefined') return null;
  const match = document.cookie.match(/(^|;)\s*csrf_token=([^;]+)/);
  return match ? decodeURIComponent(match[2].trim()) : null;
}

export function getAuthHeaders(method: string = 'GET'): HeadersInit {
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
  };
  const upperMethod = method.toUpperCase();
  if (['POST', 'PUT', 'PATCH', 'DELETE'].includes(upperMethod)) {
    const csrf = getCsrfToken();
    if (csrf) {
      headers['X-CSRF-Token'] = csrf;
    }
  }
  return headers;
}

let isRefreshing = false;
// Requests that got a 401 while a refresh was already running. Each is told whether the
// refresh worked, so none of them waits forever when it fails.
let refreshSubscribers: ((refreshed: boolean) => void)[] = [];

function subscribeTokenRefresh(cb: (refreshed: boolean) => void) {
  refreshSubscribers.push(cb);
}

function notifyRefreshSubscribers(refreshed: boolean) {
  const subscribers = refreshSubscribers;
  refreshSubscribers = [];
  subscribers.forEach(cb => cb(refreshed));
}

export async function authFetch(url: string, init?: RequestInit): Promise<Response> {
  const requestUrl = url.startsWith('http') ? url : `${API_BASE}${url}`;
  const method = (init?.method || 'GET').toUpperCase();
  const defaultHeaders = getAuthHeaders(method) as Record<string, string>;
  const headers: Record<string, string> = {
    ...defaultHeaders,
    ...(((init?.headers as Record<string, string>) || {})),
  };
  // Let the browser set the multipart boundary for file uploads.
  if (typeof FormData !== 'undefined' && init?.body instanceof FormData) {
    delete headers['Content-Type'];
  }

  const response = await fetch(requestUrl, {
    ...init,
    credentials: 'include',
    headers,
  });

  if (response.status === 401 && typeof window !== 'undefined' && !url.includes('/auth/login') && !url.includes('/auth/refresh')) {
    if (!isRefreshing) {
      isRefreshing = true;
      let refreshed = false;
      try {
        const csrfToken = getCsrfToken();
        const refreshRes = await fetch(`${API_BASE}/api/v1/auth/refresh`, {
          method: 'POST',
          credentials: 'include',
          headers: {
            'Content-Type': 'application/json',
            ...(csrfToken ? { 'X-CSRF-Token': csrfToken } : {})
          },
        });

        if (refreshRes.ok) {
          refreshed = true;
          // Replay original request with rotated cookies
          return fetch(requestUrl, {
            ...init,
            credentials: 'include',
            headers: {
              ...headers,
              ...(getCsrfToken() ? { 'X-CSRF-Token': getCsrfToken()! } : {})
            },
          });
        } else {
          if (!window.location.pathname.startsWith('/login') && !window.location.pathname.startsWith('/guest')) {
            window.location.href = `/login?redirect=${encodeURIComponent(window.location.pathname)}`;
          }
        }
      } catch {
        // network error: treated as a failed refresh below
      } finally {
        isRefreshing = false;
        notifyRefreshSubscribers(refreshed);
      }
    } else {
      return new Promise((resolve, reject) => {
        subscribeTokenRefresh((refreshed) => {
          if (!refreshed) {
            // Hand back the original 401 so the caller can show its error state.
            resolve(response);
            return;
          }
          fetch(requestUrl, {
            ...init,
            credentials: 'include',
            headers: {
              ...headers,
              ...(getCsrfToken() ? { 'X-CSRF-Token': getCsrfToken()! } : {})
            },
          }).then(resolve, reject);
        });
      });
    }
  }

  return response;
}

export async function getCurrentSession(): Promise<any> {
  try {
    const res = await authFetch('/api/v1/auth/me');
    if (res.ok) {
      return await res.json();
    }
  } catch {}
  return null;
}

export async function logout(): Promise<void> {
  try {
    const csrfToken = getCsrfToken();
    await fetch(`${API_BASE}/api/v1/auth/logout`, {
      method: 'POST',
      credentials: 'include',
      headers: {
        'Content-Type': 'application/json',
        ...(csrfToken ? { 'X-CSRF-Token': csrfToken } : {})
      }
    });
  } catch {}
  if (typeof window !== 'undefined') {
    window.location.href = '/login';
  }
}
