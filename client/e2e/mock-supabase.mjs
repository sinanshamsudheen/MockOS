// Minimal Supabase Auth (GoTrue) stand-in for the Playwright smoke test. Lets the real
// @supabase/ssr code paths run (OAuth redirect → PKCE code exchange → cookie session →
// proxy getUser) with no network access. Test-only; never bundled.
import { createServer } from "node:http";

const PORT = Number(process.env.MOCK_SUPABASE_PORT ?? 54329);
const user = {
  id: "00000000-0000-4000-8000-000000000001",
  aud: "authenticated",
  role: "authenticated",
  email: "asha@example.test",
  app_metadata: { provider: "google", providers: ["google"] },
  user_metadata: { full_name: "Asha Test" },
  created_at: "2026-12-01T00:00:00Z",
};

const b64 = (obj) => Buffer.from(JSON.stringify(obj)).toString("base64url");

function session() {
  const exp = Math.floor(Date.now() / 1000) + 3600;
  const accessToken = `${b64({ alg: "HS256", typ: "JWT" })}.${b64({
    sub: user.id,
    aud: "authenticated",
    role: "authenticated",
    email: user.email,
    exp,
    iat: exp - 3600,
    session_id: "mock-session",
  })}.mock-signature`;
  return {
    access_token: accessToken,
    token_type: "bearer",
    expires_in: 3600,
    expires_at: exp,
    refresh_token: "mock-refresh-token",
    user,
  };
}

const cors = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers": "*",
  "Access-Control-Allow-Methods": "GET,POST,PUT,DELETE,OPTIONS",
};

function send(res, status, body) {
  res.writeHead(status, { "Content-Type": "application/json", ...cors });
  res.end(body === undefined ? "" : JSON.stringify(body));
}

createServer((req, res) => {
  const url = new URL(req.url ?? "/", `http://localhost:${PORT}`);
  if (req.method === "OPTIONS") return send(res, 204);
  const path = url.pathname;

  if (path === "/health") return send(res, 200, { ok: true });
  // OAuth: bounce straight back to the app callback with a code.
  if (path === "/auth/v1/authorize") {
    const redirect = new URL(
      url.searchParams.get("redirect_to") ?? "http://localhost:3100/auth/callback",
    );
    redirect.searchParams.set("code", "mock-auth-code");
    res.writeHead(302, { Location: redirect.toString(), ...cors });
    return res.end();
  }
  if (path === "/auth/v1/otp" && req.method === "POST") return send(res, 200, {});
  if (path === "/auth/v1/token" && req.method === "POST") return send(res, 200, session());
  if (path === "/auth/v1/user") {
    const auth = req.headers.authorization ?? "";
    return auth.startsWith("Bearer ") && auth.split(".").length === 3
      ? send(res, 200, user)
      : send(res, 401, { code: 401, msg: "invalid JWT" });
  }
  if (path === "/auth/v1/logout") return send(res, 204);
  return send(res, 404, { msg: `mock-supabase: no route for ${req.method} ${path}` });
}).listen(PORT, () => {
  console.log(`mock-supabase listening on http://localhost:${PORT}`);
});
