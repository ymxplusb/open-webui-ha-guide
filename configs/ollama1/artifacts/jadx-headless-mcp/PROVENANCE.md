# jadx-headless-mcp.jar (ollama-1, jadx-headless-mcp.service) — provenance

OP #1076, recorded 2026-11-24.

| Item | Value |
|---|---|
| File on ollama-1 | `/opt/reverse-engineering/jadx/jadx-headless-mcp.jar` (claude_admin 0664, mtime 2026-11-19 05:20:29 UTC) |
| Size | 71,084,739 bytes |
| sha256 | `4ef9a3c0797250fa01e9275c5a531a70b2896e19f3a7b22701e48260af731977` |
| Maven coordinates (pom.properties) | `com.zin.jadxheadless:jadx-headless-mcp-v2:1.4.0` |
| MANIFEST.MF | `Main-Class: com.zin.jadxheadless.Main`, `Created-By: Maven JAR Plugin 3.5.0`, `Build-Jdk-Spec: 17`. No Implementation-Title/Version/URL entries. |
| Built against | jadx 1.5.5 (io.github.skylot), MCP Java SDK 1.1.3, Jetty 12.0.16, sqlite-jdbc 3.45.3.0 |

## Upstream

- Project: https://github.com/Samael-Z/jadx-headless-mcp ("jadx无头mcp")
- Release: **v1.4.0**, published 2026-06-09T04:39:54Z by GitHub Actions; tag `v1.4.0` -> commit `9f7d5668c893448c8b3eceadd0713ef7e8c39877`
- Asset: `jadx-headless-mcp-v2.jar`
  https://github.com/Samael-Z/jadx-headless-mcp/releases/download/v1.4.0/jadx-headless-mcp-v2.jar
- GitHub's asset digest: `sha256:4ef9a3c0797250fa01e9275c5a531a70b2896e19f3a7b22701e48260af731977`, 71,084,739 bytes
  — **identical** to the file on ollama-1 (checked via the GitHub releases API, 2026-11-24).

## How it got there

Installed 2026-11-19 05:20 UTC by a Codex session on James's desktop (.50.198) as claude_admin:
`curl -fL --retry 3 -o jadx-headless-mcp.jar https://github.com/Samael-Z/jadx-headless-mcp/releases/download/v1.4.0/jadx-headless-mcp-v2.jar`
(Codex rollout `~/.codex/sessions/2026/11/16/rollout-2026-11-16T20-05-27-01a1e777-…jsonl`; ollama-1 sshd/sudo log at 05:20:27 agrees).
The file was renamed from `jadx-headless-mcp-v2.jar` to `jadx-headless-mcp.jar`; content unchanged.

## Caveats

- The upstream repository has **no LICENSE file** (GitHub reports no license). Keep this copy internal; do not redistribute.
- Single upstream maintainer; a release asset can be deleted or replaced. Always check the sha256 above before installing.

## Saved copies

1. This directory: `C:\Users\labadmin\Scripts\owui-ha\configs\ollama1\artifacts\jadx-headless-mcp\jadx-headless-mcp.jar` (+ `SHA256SUMS`).
2. ollama-1 itself (the live file).
3. No backup share was reachable from this workstation on 2026-11-24 (TrueNAS `\10.1.2.247\fileshare` = permission denied for the desktop user; the truenas2 rrsync targets are write-only per-host keys for GitLab/ClickHouse). An off-host copy on a backup share is still **outstanding**.

## Related: Ghidra 12.2 distribution zip

Not on ollama-1 any more (only `Extensions/Ghidra/*.zip` from inside the unpacked tree). The installed tree is
`application.version=12.2`, build date 2026-Oct-16 1220 UTC, i.e. the official
`ghidra_12.2_PUBLIC_20261016.zip` (569,712,708 bytes, GitHub digest
`sha256:2c2cd776db3c1f6a097ba418922378ac3649cadd5e844a6f5f088ae628a7be67`) from
https://github.com/NationalSecurityAgency/ghidra/releases/download/Ghidra_12.2_build/ghidra_12.2_PUBLIC_20261016.zip
(release `Ghidra_12.2_build`, published 2026-10-22). Not saved locally.
