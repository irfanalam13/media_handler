export class ApiError extends Error {
  constructor(message: string, public readonly status: number) {
    super(message);
    this.name = "ApiError";
  }
}

function csrfCookie(): string {
  return document.cookie
    .split("; ")
    .find((row) => row.startsWith("csrftoken="))
    ?.split("=")[1] || "";
}

async function ensureCsrf(): Promise<string> {
  await fetch("/api/auth/csrf/", { credentials: "include" });
  const token = csrfCookie();
  if (!token) {
    throw new Error("Could not initialize the CSRF cookie. Reload the page and try again.");
  }
  return decodeURIComponent(token);
}

export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const method = (options.method || "GET").toUpperCase();
  const headers = new Headers(options.headers);
  if (options.body && !(options.body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
  }
  if (!["GET", "HEAD", "OPTIONS", "TRACE"].includes(method)) {
    headers.set("X-CSRFToken", await ensureCsrf());
  }
  const response = await fetch(`/api${path}`, {
    ...options,
    method,
    credentials: "include",
    headers,
  });
  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    try {
      const body = await response.json();
      message = body.detail || body.non_field_errors?.join(" ") || JSON.stringify(body);
    } catch {
      // Keep the status message for a non-JSON response.
    }
    throw new ApiError(message, response.status);
  }
  if (response.status === 204) return undefined as T;
  return response.json();
}
