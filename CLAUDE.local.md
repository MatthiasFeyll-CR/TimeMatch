# Sandbox Environment

You are running inside an isolated gVisor sandbox container. All sidecars (docker-proxy, gateway, mcp-playwright) are pre-started and healthy. If a sidecar is unreachable, report the failure — do not attempt to fix infrastructure.

## Hard Constraints

| What | Constraint |
|---|---|
| Docker | No CLI, no socket — use Docker Proxy HTTP API at `http://172.30.0.4:9090` |
| Internet | Blocked except via HTTPS_PROXY to allowlisted registries (npm, pip, git) |
| Filesystem | Read-only rootfs. Write to `/workspace` (bind-mount) or `/tmp` only |
| Secrets | No access to real values — use `process.env.VAR_NAME` in code; docker-proxy injects at container start |
| Capabilities | All dropped, no-new-privileges — cannot mount, chroot, or create namespaces |
| Network | Sandbox-internal only: gateway (.2), docker-proxy (.4), mcp-playwright (.5) on 172.30.0.0/24 |

## Docker Proxy API (orchestrator use)

All Docker operations go through `http://172.30.0.4:9090`. The proxy reads environment config from `pipeline-config.json` -> `sandbox.environments`.

```bash
# Start named environment (app, test, etc.)
curl -s -X POST http://172.30.0.4:9090/env/app/start | jq

# Stop named environment
curl -s -X POST http://172.30.0.4:9090/env/app/stop | jq

# Status of all environments + config validity
curl -s http://172.30.0.4:9090/env/status | jq

# List containers for an environment
curl -s http://172.30.0.4:9090/env/app/containers | jq

# Container logs
curl -s http://172.30.0.4:9090/env/app/logs/CONTAINER_NAME | head -50

# Access application (reverse-proxied through docker-proxy)
curl -s http://172.30.0.4:9090/api/health
```

**Error codes:** 503 = no pipeline-config.json yet (waiting for config), 422 = invalid config (compose file missing).

## Secrets

```bash
# Check available secret names (values are hidden):
curl -s http://172.30.0.4:9090/secrets/status | jq
```

- Create `.env.example` files with placeholder values (never real credentials)
- Reference env vars in code: `process.env.DATABASE_URL`, `os.environ["STRIPE_KEY"]`
- Never hardcode secrets, never create `.env` with real values, never read `/secrets/`

## Delegate to Specialized Agents

| Need | Agent | What it does |
|---|---|---|
| Container logs, status, health inspection | `sandbox-docker` | Read-only Docker Proxy queries — logs, container list, health, secrets status |
| Diagnose failures, network issues, troubleshooting | `sandbox-debug` | Systematic diagnostics — checks sidecars, logs, filesystem, network connectivity |
| Browser E2E testing | `e2e-test-writer` | Playwright MCP browser automation, /shared volume workflow, URL routing rules |

When you need container diagnostics or troubleshooting, spawn the appropriate agent rather than running curl commands yourself. This keeps your context focused on orchestration and coding.
