// Tiny fetch wrapper. Base defaults to "/api", which the Vite dev server proxies
// to the FastAPI backend (see vite.config.ts) so there's no CORS in dev. In prod
// point VITE_API_BASE at the deployed API origin.
const BASE = import.meta.env.VITE_API_BASE ?? "/api";

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
    this.name = "ApiError";
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, init);
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = (body as { detail?: string }).detail ?? detail;
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(res.status, detail);
  }
  // 204 (e.g. POST /auth/logout, /auth/change-password) has no body -
  // res.json() would throw "Unexpected end of JSON input" on the empty
  // string and reject the whole call.
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

// DELETE returns 204 (no body); check ok without parsing JSON.
async function requestNoBody(path: string, init?: RequestInit): Promise<void> {
  const res = await fetch(`${BASE}${path}`, init);
  if (!res.ok) {
    let detail = res.statusText;
    try {
      detail = ((await res.json()) as { detail?: string }).detail ?? detail;
    } catch {
      /* non-JSON / empty error body */
    }
    throw new ApiError(res.status, detail);
  }
}

export const api = {
  get: <T>(path: string) => request<T>(path),
  // For the rare case of a plain <a href> / window.location target rather
  // than a fetch() call — e.g. the landing page's download link, which
  // needs the browser to navigate through the same /api proxy prefix
  // fetch() uses, not a bare backend-relative path.
  rawUrl: (path: string) => `${BASE}${path}`,
  del: (path: string) => requestNoBody(path, { method: "DELETE" }),
  post: <T>(path: string, body?: unknown) =>
    request<T>(path, {
      method: "POST",
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    }),
  put: <T>(path: string, body: unknown) =>
    request<T>(path, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  patch: <T>(path: string, body: unknown) =>
    request<T>(path, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  upload: <T>(path: string, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<T>(path, { method: "POST", body: form });
  },
};
