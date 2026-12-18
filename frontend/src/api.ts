// Local API client. All requests go to the same-origin /api (proxied to 127.0.0.1:8000 in dev).

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

function detailText(detail: unknown): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) return detail.map((d) => `${(d.loc || []).slice(1).join(".")}: ${d.msg}`).join("; ");
  if (detail && typeof detail === "object") return JSON.stringify(detail);
  return "Request failed";
}

async function errorMessage(r: Response): Promise<string> {
  let msg = `${r.status} ${r.statusText}`;
  try { msg = detailText((await r.json()).detail); } catch { /* keep default */ }
  if (r.status === 429) msg = `Too many requests. Try again in ${r.headers.get("Retry-After") ?? "a few"} seconds.`;
  return msg;
}

async function req<T>(method: string, path: string, body?: unknown, isForm = false): Promise<T> {
  const init: RequestInit = { method, headers: {} };
  if (body !== undefined) {
    if (isForm) init.body = body as FormData;
    else { init.body = JSON.stringify(body); (init.headers as Record<string, string>)["Content-Type"] = "application/json"; }
  }
  const r = await fetch(`/api${path}`, init);
  if (!r.ok) throw new ApiError(r.status, await errorMessage(r));
  if (r.status === 204) return undefined as T;
  return r.json() as Promise<T>;
}

export const api = {
  get: <T,>(p: string) => req<T>("GET", p),
  post: <T,>(p: string, b?: unknown) => req<T>("POST", p, b),
  patch: <T,>(p: string, b: unknown) => req<T>("PATCH", p, b),
  del: (p: string) => req<void>("DELETE", p),
  form: <T,>(p: string, f: FormData) => req<T>("POST", p, f, true),
};

/** POST /api/chat/stream and dispatch each server-sent event to `onEvent`. */
export async function chatStream(body: unknown, onEvent: (kind: string, payload: any) => void, signal?: AbortSignal): Promise<void> {
  const r = await fetch("/api/chat/stream", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), signal });
  if (!r.ok || !r.body) {
    onEvent("error", { detail: await errorMessage(r) });
    return;
  }
  const reader = r.body.getReader();
  const dec = new TextDecoder();
  let buf = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += dec.decode(value, { stream: true });
    let idx;
    while ((idx = buf.indexOf("\n\n")) >= 0) {
      const raw = buf.slice(0, idx);
      buf = buf.slice(idx + 2);
      const ev = /^event: (.*)$/m.exec(raw)?.[1];
      const data = /^data: (.*)$/m.exec(raw)?.[1];
      if (!ev || data === undefined) continue;
      try { onEvent(ev, JSON.parse(data)); } catch { /* ignore malformed event */ }
    }
  }
}

export const fmtDate = (v: string | null | undefined) => (v ? v.slice(0, 10) : "—");
export const label = (s: string | null | undefined) => (s ? s.replace(/_/g, " ") : "—");
