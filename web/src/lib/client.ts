"use client";
// Browser-side calls go to the same origin (/api/v1), carrying the session cookie and the CSRF token.
function csrf(): string {
  const m = document.cookie.match(/(?:^|; )csrftoken=([^;]+)/);
  return m ? decodeURIComponent(m[1]) : "";
}

export async function call<T>(path: string, init: RequestInit & { json?: unknown } = {}): Promise<T> {
  const headers: Record<string, string> = { accept: "application/json" };
  if (init.method && init.method !== "GET") {
    if (!csrf()) await fetch("/api/v1/meta", { credentials: "same-origin" });
    headers["x-csrftoken"] = csrf();
  }
  if (init.json !== undefined) headers["content-type"] = "application/json";
  const res = await fetch(`/api/v1${path}`, {
    ...init, credentials: "same-origin", headers: { ...headers, ...(init.headers as Record<string, string>) },
    body: init.json !== undefined ? JSON.stringify(init.json) : init.body,
  });
  if (!res.ok) {
    let detail = String(res.status);
    try { detail = ((await res.json()) as { detail?: string }).detail ?? detail; } catch { /* not json */ }
    throw Object.assign(new Error(detail), { status: res.status });
  }
  return (await res.json()) as T;
}

/** Usage event (ids and sizes only; copied text is never sent). */
export function track(kind: string, objectId = "", data: Record<string, string | number | boolean> = {}) {
  try {
    const body = new Blob([JSON.stringify({ kind, object_id: objectId, data })], { type: "application/json" });
    if (!(navigator.sendBeacon && navigator.sendBeacon("/api/v1/events", body))) {
      void fetch("/api/v1/events", { method: "POST", body, credentials: "same-origin", keepalive: true });
    }
  } catch { /* never block the UI */ }
}
