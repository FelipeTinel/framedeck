import type { AuthSessionResponse } from "./types";

const API_BASE = "/api/v1";
const WAKE_DELAY_MS = 2500;
const AUTH_SKIP_REFRESH_PATHS = new Set([
  "/auth/refresh",
  "/auth/login",
  "/auth/register",
  "/auth/reset-password",
  "/auth/logout",
]);

let accessToken: string | null = null;
let refreshPromise: Promise<AuthSessionResponse | null> | null = null;
let wakingCount = 0;

const wakingListeners = new Set<(waking: boolean) => void>();

export class ApiError extends Error {
  status: number;
  detail: string;

  constructor(status: number, detail: string) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

export function getAccessToken(): string | null {
  return accessToken;
}

export function setAccessToken(token: string | null): void {
  accessToken = token;
}

export function subscribeServerWaking(listener: (waking: boolean) => void): () => void {
  wakingListeners.add(listener);
  listener(wakingCount > 0);
  return () => {
    wakingListeners.delete(listener);
  };
}

function setWakingDelta(delta: number): void {
  const prev = wakingCount > 0;
  wakingCount = Math.max(0, wakingCount + delta);
  const next = wakingCount > 0;
  if (prev !== next) {
    for (const listener of wakingListeners) {
      listener(next);
    }
  }
}

async function fetchWithWakeStatus(url: string, init: RequestInit): Promise<Response> {
  let markedWaking = false;
  const timer = window.setTimeout(() => {
    markedWaking = true;
    setWakingDelta(1);
  }, WAKE_DELAY_MS);

  try {
    let response = await fetch(url, init);
    if (response.status === 502 || response.status === 503) {
      if (!markedWaking) {
        markedWaking = true;
        setWakingDelta(1);
      }
      await new Promise((resolve) => window.setTimeout(resolve, 1500));
      response = await fetch(url, init);
    }
    return response;
  } finally {
    window.clearTimeout(timer);
    if (markedWaking) {
      setWakingDelta(-1);
    }
  }
}

async function parseErrorDetail(response: Response): Promise<string> {
  try {
    const data = (await response.json()) as { detail?: unknown };
    if (typeof data.detail === "string") return data.detail;
    if (data.detail) return JSON.stringify(data.detail);
  } catch {
    // ignore non-JSON error body
  }
  return response.statusText || `HTTP ${response.status}`;
}

/**
 * Single-flight refresh: concurrent 401 responses share one POST /auth/refresh
 * call to avoid triggering backend refresh-token reuse detection.
 */
export function refreshSession(): Promise<AuthSessionResponse | null> {
  if (refreshPromise) {
    return refreshPromise;
  }

  refreshPromise = (async () => {
    try {
      const response = await fetchWithWakeStatus(`${API_BASE}/auth/refresh`, {
        method: "POST",
        credentials: "include",
      });
      if (!response.ok) {
        accessToken = null;
        return null;
      }
      const session = (await response.json()) as AuthSessionResponse;
      accessToken = session.access_token;
      return session;
    } catch {
      accessToken = null;
      return null;
    } finally {
      refreshPromise = null;
    }
  })();

  return refreshPromise;
}

export async function apiRequest<T>(
  path: string,
  options: RequestInit = {},
  hasRetried = false,
): Promise<T> {
  const headers = new Headers(options.headers);
  if (options.body && !(options.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (accessToken && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${accessToken}`);
  }

  const response = await fetchWithWakeStatus(`${API_BASE}${path}`, {
    ...options,
    headers,
    credentials: "include",
  });

  if (response.status === 401 && !hasRetried && !AUTH_SKIP_REFRESH_PATHS.has(path)) {
    const refreshed = await refreshSession();
    if (refreshed) {
      return apiRequest<T>(path, options, true);
    }
  }

  if (!response.ok) {
    const detail = await parseErrorDetail(response);
    throw new ApiError(response.status, detail);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  return (await response.json()) as T;
}
