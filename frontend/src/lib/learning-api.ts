export async function request<T>(path: string, method = "GET", body?: object): Promise<T> {
  const response = await fetch(`/api/learning/${path}`, {
    method,
    headers: body ? { "content-type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
    cache: "no-store",
  });
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(typeof error.detail === "string" ? error.detail : "The request failed. Try again.");
  }
  return response.status === 204 ? undefined as T : response.json();
}
