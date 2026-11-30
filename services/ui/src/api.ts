declare global {
  interface Window {
    __IDEA_CONFIG__?: { apiBase: string };
  }
}

export const apiBase = () => window.__IDEA_CONFIG__?.apiBase ?? "/api";

export async function api<T>(
  path: string,
  method = "GET",
  data?: unknown,
  extra?: Record<string, string>,
): Promise<T> {
  const response = await fetch(apiBase() + path, {
    signal: AbortSignal.timeout(20000),
    method,
    credentials: "include",
    headers: { "Content-Type": "application/json", ...extra },
    body: data === undefined ? undefined : JSON.stringify(data),
  });
  const value = await response.json();
  if (!response.ok) {
    const detail = Array.isArray(value.detail)
      ? value.detail.map((x: { msg: string }) => x.msg).join(". ")
      : value.detail;
    throw new Error(detail || "The request could not be completed.");
  }
  return value as T;
}
