#!/usr/bin/env python3
"""
Reproducible benchmark: Cloudflare CLI (cf 1.0) vs. Wrangler vs. Cloudflare MCP Server.
Measures cold-start latency, peak RSS (/usr/bin/time -l on macOS / GNU time -v on Linux),
command catalog coverage, and o200k_base token cost of MCP tools/list vs. cf progressive discovery.
"""
import json
import os
import pathlib
import platform
import re
import statistics
import subprocess
import time
import tiktoken

ROOT = pathlib.Path(__file__).resolve().parent
ENC = tiktoken.get_encoding("o200k_base")

with open(ROOT / "config.json") as f:
    CFG = json.load(f)

BASE_ENV = {
    **os.environ,
    **CFG["telemetry_env"],
    "CLOUDFLARE_API_TOKEN": "bench_dummy_token_00000000000000000000",
}
CLEAN_HUMAN_ENV = {
    k: v for k, v in BASE_ENV.items()
    if not any(p in k for p in (
        "ANTIGRAVITY", "CLAUDE", "CODEX", "CURSOR",
        "GEMINI_CLI", "AI_AGENT", "COPILOT", "OPENCODE"
    ))
}
AGENT_ENV = {
    **CLEAN_HUMAN_ENV,
    "CLAUDECODE": "1",
    "CLAUDE_CODE_SESSION_ID": "bench-session-01",
}

def count_tokens(text: str) -> int:
    return len(ENC.encode(text))

def parse_rss_mib(stderr_text: str) -> float:
    if platform.system() == "Darwin":
        m = re.search(r"(\d+)\s+maximum resident set size", stderr_text)
        return (int(m.group(1)) / (1024 * 1024)) if m else 0.0
    m = re.search(r"Maximum resident set size \(kbytes\):\s*(\d+)", stderr_text)
    return (int(m.group(1)) / 1024.0) if m else 0.0

def timed_run(cmd, cwd=ROOT, env=AGENT_ENV):
    time_flag = "-l" if platform.system() == "Darwin" else "-v"
    runs = CFG["runs_per_command"]
    warmup = CFG["warmup_runs"]
    times_ms, rss_mib = [], []
    last_stdout = ""
    for i in range(runs):
        t0 = time.perf_counter()
        proc = subprocess.run(
            ["/usr/bin/time", time_flag, *cmd],
            cwd=str(cwd),
            env=env,
            capture_output=True,
            text=True,
        )
        dt = (time.perf_counter() - t0) * 1000.0
        if proc.returncode != 0:
            raise RuntimeError(f"Command failed ({proc.returncode}): {cmd}\n{proc.stderr}")
        if i >= warmup:
            times_ms.append(dt)
            rss_mib.append(parse_rss_mib(proc.stderr))
        last_stdout = proc.stdout
    return {
        "median_ms": round(statistics.median(times_ms), 1),
        "p95_ms": round(max(times_ms), 1),
        "median_rss_mib": round(statistics.median(rss_mib), 1),
        "stdout_bytes": len(last_stdout.encode("utf-8")),
        "stdout_tokens": count_tokens(last_stdout),
    }

def inspect_cf_catalog():
    meta_dir = ROOT / "node_modules" / "cf" / "dist" / "_meta"
    auto = json.loads((meta_dir / "commands.json").read_text())
    hw = json.loads((meta_dir / "hand-written-commands.json").read_text())
    auto_cmds = auto["commands"]
    hw_cmds = hw["commands"]
    descs = auto.get("descriptions", [])

    synthetic_mcp_tools = []
    for c in auto_cmds:
        d = c.get("description")
        if isinstance(d, int) and isinstance(descs, list) and d < len(descs):
            d = descs[d]
        synthetic_mcp_tools.append({
            "name": c.get("command", "").replace(" ", "_"),
            "description": d or c.get("summary", ""),
            "inputSchema": {
                "type": "object",
                "properties": {
                    o.get("name", "arg"): {"type": o.get("type", "string")}
                    for o in (c.get("options") or [])
                },
            },
        })
    full_api_mcp_json = json.dumps({"tools": synthetic_mcp_tools})
    return {
        "auto_commands": len(auto_cmds),
        "handwritten_commands": len(hw_cmds),
        "total_commands": len(auto_cmds) + len(hw_cmds),
        "full_api_as_mcp_tools_bytes": len(full_api_mcp_json.encode("utf-8")),
        "full_api_as_mcp_tools_tokens": count_tokens(full_api_mcp_json),
    }

def measure_mcp_server():
    idx_path = ROOT / "node_modules" / "@cloudflare" / "mcp-server-cloudflare" / "dist" / "index.js"
    times_ms = []
    tools_payload = ""
    for i in range(CFG["runs_per_command"]):
        t0 = time.perf_counter()
        proc = subprocess.Popen(
            ["node", str(idx_path), "run", "00000000000000000000000000000000"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=CLEAN_HUMAN_ENV,
            text=True,
        )
        reqs = "\n".join([
            json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "bench", "version": "1.0"}}}),
            json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
            json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}),
        ]) + "\n"
        assert proc.stdin is not None and proc.stdout is not None
        proc.stdin.write(reqs)
        proc.stdin.flush()
        while True:
            line = proc.stdout.readline()
            if not line:
                break
            if '"id":2' in line or '"id": 2' in line:
                tools_payload = line.strip()
                break
        dt = (time.perf_counter() - t0) * 1000.0
        proc.terminate()
        proc.wait(timeout=5)
        if i >= CFG["warmup_runs"]:
            times_ms.append(dt)
    tools = json.loads(tools_payload).get("result", {}).get("tools", [])
    return {
        "handshake_median_ms": round(statistics.median(times_ms), 1),
        "tool_count": len(tools),
        "tools_list_bytes": len(tools_payload.encode("utf-8")),
        "tools_list_tokens": count_tokens(tools_payload),
    }

def ensure_fixture_symlinks():
    nm = ROOT / "node_modules"
    for sub in ("worker-wrangler", "worker-vite"):
        target = ROOT / "fixtures" / sub / "node_modules"
        if not target.exists():
            target.symlink_to(nm)

def main():
    ensure_fixture_symlinks()
    cf = str(ROOT / "node_modules" / ".bin" / "cf")
    wr = str(ROOT / "node_modules" / ".bin" / "wrangler")
    zone = "023e105f4ecef8ad9ca31a8372d0c353"

    out = {
        "catalog": inspect_cf_catalog(),
        "mcp_stdio": measure_mcp_server(),
        "cf_version": timed_run([cf, "--version"]),
        "wrangler_version": timed_run([wr, "--version"]),
        "cf_help_human": timed_run([cf, "--help"], env=CLEAN_HUMAN_ENV),
        "cf_help_agent": timed_run([cf, "--help"], env=AGENT_ENV),
        "tasks": {
            "cache_purge": {
                "search": timed_run([cf, "cli", "search", "purge cached content by prefix"]),
                "schema": timed_run([cf, "schema", "cache", "purge"]),
                "dry_run": timed_run([cf, "cache", "purge", "--zone", zone, "--body", '{"prefixes":["www.example.com/blog"]}', "--dry-run"]),
            },
            "dns_create": {
                "search": timed_run([cf, "cli", "search", "create a dns record"]),
                "schema": timed_run([cf, "schema", "dns", "records", "create"]),
                "dry_run": timed_run([cf, "dns", "records", "create", "--zone", zone, "--body", '{"type":"A","name":"api.example.com","content":"192.0.2.10","ttl":300,"proxied":true}', "--dry-run"]),
            },
            "r2_create": {
                "search": timed_run([cf, "cli", "search", "create an r2 bucket"]),
                "schema": timed_run([cf, "schema", "r2", "buckets", "create"]),
            },
            "d1_create": {
                "search": timed_run([cf, "cli", "search", "create a d1 database"]),
                "schema": timed_run([cf, "schema", "d1", "create"]),
            },
        },
        "cf_build_vite_backend": timed_run([cf, "build"], cwd=ROOT / "fixtures" / "worker-vite"),
        "cf_build_wrangler_backend": timed_run([cf, "build"], cwd=ROOT / "fixtures" / "worker-wrangler"),
        "wrangler_build_dryrun": timed_run([wr, "deploy", "--dry-run", "--outdir", "dist-wrangler"], cwd=ROOT / "fixtures" / "worker-wrangler"),
    }
    out_dir = ROOT / "results"
    out_dir.mkdir(exist_ok=True)
    (out_dir / "summary.json").write_text(json.dumps(out, indent=2) + "\n")
    print(json.dumps(out, indent=2))

if __name__ == "__main__":
    main()
