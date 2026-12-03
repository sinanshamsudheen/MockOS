# Infrastructure, Deployment & CI/CD

## 1. Topology

```
Cloudflare
 ├─ DNS: mockos.<tld> (proxied) → Workers (Next.js)
 │       api.mockos.<tld> (DNS-only or proxied*) → EC2 Elastic IP
 │       turn.mockos.<tld> (DNS-only, MUST NOT be proxied) → EC2 Elastic IP
 └─ Workers: Next.js app (vinext)

AWS (single region, chosen by Phase 1 latency benchmark)
 ├─ VPC (1 public subnet) + IGW
 ├─ EC2 (Ubuntu LTS / Amazon Linux 2023, Docker + Compose plugin)
 │   └─ docker compose: caddy, mockos-server, piston, coturn
 ├─ Elastic IP
 ├─ ECR repo: mockos-server
 ├─ Secrets Manager: mockos/prod/app
 ├─ IAM: instance role (ECR pull, secret read, SSM), GitHub OIDC deploy roles
 ├─ CloudWatch: instance metrics, log group (optional), AWS Budget alarm
 └─ S3: OpenTofu state bucket (versioned, encrypted)

Supabase (managed, outside IaC): Postgres + Auth + Storage
```
\* WebRTC media and TURN cannot go through Cloudflare's HTTP proxy. The REST API can be proxied (adds DDoS protection) — the SDP offer is plain HTTPS. If proxied, set Cloudflare SSL mode to Full (strict).

**Instance sizing:** start with a 2 vCPU / 8 GB general-purpose or compute instance (e.g. `t3.large` or `c7i.large`). Pipecat sessions are light; Piston compiling Java/C++ is the heaviest load. Enable unlimited CPU credits if using burstable `t3`. 30 GB gp3 EBS.

## 2. Repository layout

```
infrastructure/
├── root.hcl                      # remote_state (S3 + use_lockfile), provider generation, common inputs
├── modules/                      # our OpenTofu modules (thin wrappers around registry modules where possible)
│   ├── network/                  # VPC, subnet, IGW, routes, security groups
│   ├── compute/                  # EC2, EIP, instance profile, user_data (docker, compose, ssm agent)
│   ├── ecr/
│   ├── secrets/                  # secret container only — values set out-of-band, never in state
│   ├── github-oidc/              # OIDC provider + deploy roles (infra-plan, infra-apply, server-deploy)
│   ├── monitoring/               # budgets, alarms, SNS email
│   └── cloudflare/               # DNS records, Workers route/custom domain
├── live/
│   ├── _env/prod.hcl             # environment-wide inputs (domain, region, instance type)
│   └── prod/
│       ├── global/github-oidc/terragrunt.hcl
│       ├── global/state-bootstrap/ # one-time: S3 bucket (created with local state, then migrated)
│       └── <region>/
│           ├── network/terragrunt.hcl
│           ├── ecr/terragrunt.hcl
│           ├── secrets/terragrunt.hcl
│           ├── compute/terragrunt.hcl     # dependency "network", "ecr", "secrets"
│           ├── monitoring/terragrunt.hcl
│           └── cloudflare/terragrunt.hcl  # dependency "compute" (EIP)
└── compose/
    ├── docker-compose.prod.yml   # pulled onto EC2 by deploy job
    ├── Caddyfile
    ├── turnserver.conf.tmpl
    └── piston-packages.txt
```

- **Tooling:** Terragrunt + **OpenTofu** (`terraform_binary = "tofu"` / `TG_TF_PATH=tofu`). Pin versions in `.tool-versions` / `mise.toml`.
- Prefer well-known registry modules (e.g. `terraform-aws-modules/vpc`, `/ec2-instance`, `/iam` OIDC) over hand-written resources — same "library first" rule as app code.
- Remote state: S3 backend with `use_lockfile = true` (native S3 locking; no DynamoDB). ⚠ VERIFY your OpenTofu/Terragrunt versions support it.
- Secret **values** are never in OpenTofu code or state. The `secrets` module creates the secret; values are set via `aws secretsmanager put-secret-value` (documented runbook) or the console.
- No Supabase provider in IaC (manual, documented in §6).

## 3. Runtime (Docker Compose on EC2)

```yaml
# infrastructure/compose/docker-compose.prod.yml (sketch)
services:
  caddy:
    image: caddy:2
    ports: ["80:80", "443:443"]     # Caddy owns 443 on the primary IP; TURNS port: see port plan below
    volumes: [./Caddyfile:/etc/caddy/Caddyfile, caddy_data:/data]
    depends_on: [server]
  server:
    image: ${ECR_REPO}:${IMAGE_TAG}
    environment:
      APP_ENV: prod
      AWS_REGION: ${AWS_REGION}
      SECRETS_ID: mockos/prod/app
    network_mode: host              # simplest for WebRTC UDP media; or publish a fixed UDP range
    restart: unless-stopped
  piston:
    image: ghcr.io/engineer-man/piston
    privileged: true
    networks: [sandbox]
    volumes: [piston_packages:/piston/packages]
    restart: unless-stopped
  coturn:
    image: coturn/coturn
    network_mode: host
    volumes: [./turnserver.conf:/etc/coturn/turnserver.conf:ro]
    restart: unless-stopped
networks:
  sandbox: { internal: true }
```

Port plan (choose one and document it):
- **Option A (simple, start here):** TURN over TLS on **5349/TCP** + 3478/UDP+TCP; Caddy owns 443. Some campus firewalls block 5349, so test on real campus Wi-Fi in Phase 1.
- **Option B (robust):** TURNS on **443/TCP** on a **second Elastic IP / ENI** so it doesn't collide with Caddy. Recommended if Phase 1 testing on campus Wi-Fi shows failures with Option A.

⚠ The `server` container needs both the internal `sandbox` network (to reach Piston) and UDP reachability for WebRTC. With `network_mode: host`, expose Piston on `127.0.0.1:2000` only instead of the internal network, or run the server on a bridge network with a published UDP port range configured in Pipecat/aiortc. Decide during Phase 1 and update this doc.

## 4. CI/CD (GitHub Actions)

All workflows: minimal `permissions`, actions pinned by SHA, `concurrency` groups, path filters.

| Workflow | Trigger | Steps |
|---|---|---|
| `server-ci.yml` | PR/push touching `server/**` | `astral-sh/setup-uv` → `uv sync --frozen` → `ruff format --check` → `ruff check` → `ty check` → `lint-imports` → `pytest` (Testcontainers Postgres+pgvector) → alembic upgrade/downgrade smoke → export `openapi.json` artifact |
| `client-ci.yml` | PR/push touching `client/**` or `server/**/api/**` | pnpm install `--frozen-lockfile` → `biome ci` → `tsc --noEmit` → `depcruise` → `pnpm generate` (Kubb + realtime types from the committed `server/openapi.json` / `server/schemas/realtime.json`) → `git diff --exit-code src/gen` → `vitest run` → `pnpm build` (vinext `vite build`) → bundle secret scan; nightly/dispatch: Playwright smoke |
| `security.yml` | PR + weekly | gitleaks, osv-scanner, (trivy on image in deploy) |
| `infra.yml` | PR touching `infrastructure/**` → plan; push to main → apply | OIDC role `infra-plan` (read-only) for `terragrunt run --all plan`, post plan as PR comment; on main: GitHub Environment `prod` with **required reviewer** → role `infra-apply` → `terragrunt run --all apply` |
| `deploy-server.yml` | push to main touching `server/**` or `infrastructure/compose/**` (after server-ci passes) | OIDC role `server-deploy` → build image (Docker Buildx, cache) → trivy scan → push to ECR tagged `git-sha` → SSM `send-command` on EC2: copy compose files, `docker compose pull`, `docker compose run --rm server alembic upgrade head`, `docker compose up -d`, wait for `/readyz` → on failure, re-deploy previous tag |
| `deploy-client.yml` | push to main touching `client/**` (after client-ci passes) | build → `wrangler deploy` (Cloudflare API token secret) |
| `latency-nightly.yml` (optional, Phase 4) | schedule | run latency harness against prod with a synthetic audio fixture; post results |

Deploys never happen while a session is active: the deploy script checks `GET /admin/sessions/active-count` (admin token from Secrets Manager) and waits up to 15 min, else aborts. (`docker compose up -d` restarts the server and kills live sessions.)

## 5. Configuration & secrets flow

```
AWS Secrets Manager (mockos/prod/app JSON)
        │  GetSecretValue via instance role at process start
        ▼
pydantic-settings Settings (custom source)  ←── non-secret env from compose (APP_ENV, model names, thresholds)
```
Non-secret tunables (model names, thresholds, limits) live in `server/src/mockos/shared/config.py` defaults and can be overridden by compose env vars.

## 6. Manual setup runbook (one-time)

1. **AWS:** create account budget alarm; bootstrap state bucket (`live/prod/global/state-bootstrap`, local state → migrate).
2. **GitHub:** create `prod` environment with required reviewers; add `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID` secrets; set repo variables `AWS_REGION`, `AWS_ACCOUNT_ID`.
3. `terragrunt run --all apply` for `global/github-oidc` locally once (bootstraps OIDC), then everything else through CI.
4. **Supabase:** create `mockos-dev` and `mockos-prod` projects; enable Google provider + email magic link; enable asymmetric JWT signing keys; enable CAPTCHA; create private `resumes` bucket; create `mockos_app` DB role; note pooler connection string.
5. Put secret values into `mockos/prod/app`.
6. **Cloudflare:** zone on Cloudflare; Workers project created by first `wrangler deploy`.
7. **Providers:** create API keys with spend limits (OpenAI, Deepgram, Cartesia); create 3 Cartesia voice clones; record voice IDs in config.
8. Verify: `/readyz`, TURN test with Trickle ICE tool (`turns:` and `turn:` both relay), end-to-end interview.

## 7. Operations

- **Access:** SSM Session Manager (no SSH keys, port 22 closed).
- **Logs:** `docker compose logs`, Logfire for app traces. Optional CloudWatch agent.
- **Backups:** Supabase free tier has limited backups — weekly `pg_dump` via a scheduled GitHub Action (OIDC → fetch DB URL secret → dump → encrypt → upload to a private S3 bucket with lifecycle 30 days).
- **Keep-alive:** scheduled GitHub Action pings `/readyz` (touches DB) daily so the free Supabase project doesn't pause.
- **Cost:** EC2 is the main fixed cost — stop the instance during long idle periods (holidays) via a manual workflow `ec2-power.yml` (start/stop).
