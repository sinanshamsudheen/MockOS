import { env } from "@/lib/env";

// Fetch client used by every Kubb-generated operation (docs/FRONTEND.md §2).
// Attaches the Supabase bearer token and maps RFC 9457 problem+json errors to ApiError.

export type Auth = {
  type: string;
  scheme?: string;
  name?: string;
  in?: string;
  scopes?: Array<string>;
  flows?: Record<string, Record<string, string>>;
  metadataUrl?: string;
  url?: string;
};

export type RequestConfig = {
  method: "GET" | "PUT" | "PATCH" | "POST" | "DELETE" | "OPTIONS" | "HEAD";
  url: string;
  baseURL?: string;
  headers?: object;
  path?: object;
  query?: object;
  cookies?: object;
  body?: unknown;
  signal?: AbortSignal;
  parseAs?: "json" | "text" | "blob" | "arrayBuffer" | "stream";
  contentType?: string | { request?: string; response?: string };
  throwOnError?: boolean;
  security?: Array<Auth | Array<Auth>>;
  styles?: object;
  client?: typeof client;
};

type DataShape = {
  body?: unknown;
  cookies?: unknown;
  headers?: unknown;
  path?: unknown;
  query?: unknown;
};

export type Options<TData extends DataShape, ThrowOnError extends boolean = true> = Omit<
  RequestConfig,
  keyof DataShape | "url" | "method"
> &
  TData & { throwOnError?: ThrowOnError };

type SuccessStatusCode = "200" | "201" | "202" | "203" | "204" | "205" | "206" | "2xx";
type DataOf<T> = T extends { contentType: string; data: infer TData } ? TData : T;
/** Body type of the operation's 2xx responses. */
export type SuccessOf<TResponses> = DataOf<
  TResponses[Extract<keyof TResponses, SuccessStatusCode>]
>;

type Success<TResponses> = {
  data: SuccessOf<TResponses>;
  error: undefined;
  response: Response;
};
type Failure = { data: undefined; error: ApiError; response: Response };

export type RequestResult<
  TResponses,
  ThrowOnError extends boolean = true,
> = ThrowOnError extends true ? Success<TResponses> : Success<TResponses> | Failure;

export type ResponseErrorConfig<TError = unknown> = ApiError & { body?: TError };

/** Typed error for every non-2xx response; `code` is the stable problem+json code. */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly detail: string | undefined;
  readonly retryAfterS: number | undefined;
  readonly body: unknown;

  constructor(status: number, body: unknown) {
    const problem = asProblem(body);
    super(problem.title ?? `Request failed with status ${status}`);
    this.name = "ApiError";
    this.status = status;
    this.code = problem.code ?? `http_${status}`;
    this.detail = problem.detail;
    this.retryAfterS = problem.retry_after_s;
    this.body = body;
  }
}

type ProblemShape = {
  title?: string;
  code?: string;
  detail?: string;
  retry_after_s?: number;
};

function asProblem(body: unknown): ProblemShape {
  if (typeof body !== "object" || body === null) return {};
  const b = body as Record<string, unknown>;
  return {
    title: typeof b.title === "string" ? b.title : undefined,
    code: typeof b.code === "string" ? b.code : undefined,
    detail: typeof b.detail === "string" ? b.detail : undefined,
    retry_after_s: typeof b.retry_after_s === "number" ? b.retry_after_s : undefined,
  };
}

type TokenGetter = () => Promise<string | undefined>;

export const settings: { baseURL: string; getToken: TokenGetter | undefined } = {
  baseURL: env.NEXT_PUBLIC_API_BASE_URL,
  getToken: undefined,
};

/** Registered once by the auth provider; returns the current Supabase access token. */
export function setTokenGetter(getter: TokenGetter | undefined): void {
  settings.getToken = getter;
}

function buildUrl(config: RequestConfig): URL {
  const path = { ...config.path } as Record<string, unknown>;
  const route = config.url.replace(/\{(\w+)\}/g, (_, key: string) =>
    encodeURIComponent(String(path[key])),
  );
  const url = new URL((config.baseURL ?? settings.baseURL) + route);
  for (const [key, value] of Object.entries(config.query ?? {})) {
    for (const item of Array.isArray(value) ? value : [value]) {
      if (item !== undefined && item !== null) url.searchParams.append(key, String(item));
    }
  }
  return url;
}

function encodeBody(body: unknown, headers: Headers): BodyInit | undefined {
  if (body === undefined) return undefined;
  if (body instanceof FormData || body instanceof Blob) return body;
  if (!headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  return JSON.stringify(body);
}

function toFormData(body: unknown): FormData {
  const form = new FormData();
  for (const [key, value] of Object.entries(body as Record<string, unknown>)) {
    if (value instanceof Blob) form.append(key, value);
    else if (value !== undefined && value !== null) form.append(key, String(value));
  }
  return form;
}

async function send<TResponses>(config: RequestConfig) {
  const headers = new Headers(config.headers as Record<string, string> | undefined);
  const needsAuth = (config.security?.length ?? 0) > 0;
  const token = needsAuth ? await settings.getToken?.() : undefined;
  if (token && !headers.has("Authorization")) headers.set("Authorization", `Bearer ${token}`);

  const requestType =
    typeof config.contentType === "string" ? config.contentType : config.contentType?.request;
  const rawBody =
    requestType === "multipart/form-data" && config.body !== undefined
      ? toFormData(config.body)
      : config.body;

  const response = await fetch(buildUrl(config), {
    method: config.method,
    headers,
    body: encodeBody(rawBody, headers),
    signal: config.signal,
  });
  const text = response.status === 204 ? "" : await response.text();
  let parsed: unknown;
  try {
    parsed = text ? JSON.parse(text) : undefined;
  } catch {
    parsed = text;
  }
  if (response.ok) {
    return { data: parsed, error: undefined, response } as Success<TResponses>;
  }
  const error = new ApiError(response.status, parsed);
  if (config.throwOnError ?? true) throw error;
  return { data: undefined, error, response } as Failure;
}

export const client = <TResponses, ThrowOnError extends boolean = true>(config: RequestConfig) =>
  send<TResponses>(config) as Promise<RequestResult<TResponses, ThrowOnError>>;

export default client;
