# Cloudflare CLI (`cf` 1.0) vs. Wrangler vs. Cloudflare MCP Benchmark

Reproducible benchmark accompanying the technical articles:

- **English:** [Cloudflare CLI (cf) 1.0 vs. Wrangler & Cloudflare MCP: Benchmark, Token Cost & Migration Guide](https://www.alekseialeinikov.com/en/blog/topics/cloud/cloudflare-cli-cf-vs-wrangler-vs-mcp-benchmark)
- **Deutsch:** [Cloudflare CLI (cf) 1.0 vs. Wrangler & Cloudflare MCP: Benchmark, Token-Kosten & Migration](https://www.alekseialeinikov.com/de/blog/topics/cloud/cloudflare-cli-cf-vs-wrangler-vs-mcp-vergleich)

## What Is Measured

1. **Cold-start latency & peak RSS memory** (`/usr/bin/time -l` on macOS, `-v` on Linux): `cf@1.0.0` vs. `wrangler@4.172.1` across 5 invocations (1 warm-up + median of 4).
2. **Command coverage & MCP token tax (`o200k_base` via `tiktoken`):**
   - Upfront `tools/list` payload of `@cloudflare/mcp-server-cloudflare@0.2.0` (89 Workers-platform tools) and full-API schema projection (`3,125` commands in `cf` 1.0).
   - Progressive discovery in `cf` 1.0 (`cf cli search` → `cf schema` → `--dry-run`) across four tasks: cache purge by prefix, DNS record creation, R2 bucket creation, and D1 database creation.
3. **Worker build pipelines:** `cf build` with `@cloudflare/vite-plugin` (`cloudflare.config.ts` → `.cloudflare/output/v1/`) vs. `cf build` on the legacy Wrangler backend vs. direct `wrangler deploy --dry-run`.

All runs set `DO_NOT_TRACK=1`, `CF_SEND_TELEMETRY=false`, and `WRANGLER_SEND_METRICS=false` and execute mutations strictly offline with `--dry-run` (no live Cloudflare credentials required).

## Reproduce Locally

```bash
npm install
python3 -m venv .venv
.venv/bin/pip install tiktoken
.venv/bin/python benchmark.py
```

Raw output is written locally to `results/summary.json` (git-ignored).
