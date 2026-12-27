// Thin wrapper around fetch. Writes send X-Requested-With, which the server requires for session requests.
export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

export async function api(method, path, body) {
  const headers = { Accept: "application/json" };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  // Sent on every request: the server requires it for signed-in requests, and a cross-site page cannot set it.
  headers["X-Requested-With"] = "snmpeye";
  const res = await fetch(path, {
    method,
    headers,
    cache: "no-store",
    credentials: "same-origin",
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  let data = null;
  if (res.status !== 204) {
    try { data = await res.json(); } catch (_) { data = null; }
  }
  if (!res.ok) {
    throw new ApiError((data && data.error) || `HTTP ${res.status}`, res.status);
  }
  return data;
}

export const get = (path) => api("GET", path);
