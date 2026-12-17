export class HttpError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

export async function identityRequest(
  path: string,
  token = "",
  body?: unknown,
  method = "POST",
) {
  const response = await fetch(path, {
    method,
    headers: {
      ...(token ? { Authorization: "Bearer " + token } : {}),
      ...(body ? { "Content-Type": "application/json" } : {}),
    },
    body: body ? JSON.stringify(body) : undefined,
    cache: "no-store",
    signal: AbortSignal.timeout(20000),
  });
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new HttpError(response.status,
      typeof data.detail === "string" ? data.detail : "Request failed",
    );
  }
  return response.status === 204 ? undefined : response.json();
}
export type Member = {
  id: string;
  email: string;
  name: string;
  role: string;
  admin: boolean;
  active: boolean;
};
