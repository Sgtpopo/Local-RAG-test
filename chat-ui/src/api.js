export const API_URL = import.meta.env.VITE_API_URL || "http://localhost:8000";

export class ApiError extends Error {
  constructor(message, status = 0, { unreachable = false } = {}) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.unreachable = unreachable;
  }
}

function formatDetail(detail) {
  if (!detail) return "";
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    // FastAPI validation errors
    return detail
      .map((d) => (d && d.msg ? `${(d.loc || []).slice(1).join(".")}: ${d.msg}` : String(d)))
      .join("; ");
  }
  return JSON.stringify(detail);
}

/**
 * Call the local FastAPI backend.
 *
 * Every request carries the X-Local-Desk header. The backend rejects state-changing
 * requests without it, which stops other websites from using the local API.
 * Responses that are not JSON (or network failures) become readable ApiErrors.
 */
export async function apiRequest(path, { method = "GET", json, body, signal } = {}) {
  const headers = { "X-Local-Desk": "1" };
  let payload = body;
  if (json !== undefined) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(json);
  }

  let res;
  try {
    res = await fetch(`${API_URL}${path}`, { method, headers, body: payload, signal });
  } catch (err) {
    if (err?.name === "AbortError") throw err;
    throw new ApiError(
      `Can't reach the local API at ${API_URL}. Is the backend running?`,
      0,
      { unreachable: true }
    );
  }

  let data = null;
  try {
    data = await res.json();
  } catch {
    data = null;
  }

  if (!res.ok) {
    throw new ApiError(
      formatDetail(data?.detail) || `Request failed (HTTP ${res.status})`,
      res.status
    );
  }
  return data ?? {};
}
