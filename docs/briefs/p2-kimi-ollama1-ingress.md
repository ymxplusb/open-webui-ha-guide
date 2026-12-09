# Phase 2 brief: sidecar TLS ingress on ollama-1 (Kimi, session labadmin-6c)

AUTHORITY: James approved 2026-11-23 (OP #1055): all MCP/tool servers and Ollama stay on ollama-1 and are reached over the network by owui-a (.166) and owui-b (.167).
00-COMMON.md rules 3-6 apply. You may make ONLY the additive changes below on ollama-1 (.202.44). Do not restart, rebind, reconfigure or stop any existing service, the open-webui container, Ollama, or the existing nginx `chat` vhost. Back up every file before editing.

Inputs: configs/ollama1/nginx-owui-sidecars.conf, ufw-owui-sidecars.txt, out/henry-sidecars-plan.md.

1. DNS: A + PTR `owui-sidecars.int.example.internal` -> 10.1.0.44 on DC1 (static).
2. Certificate from int-EXAMPLE-CA (.202.6) for owui-sidecars.int.example.internal, same method used for chat.int (RequestId 198 pattern, see memory internal-ca-int-EXAMPLE-CA). Key 0600 root on .44.
3. JADX bearer: generate a random token, store it in Vault at the path in the plan (vault-ldap-claude-admin memory for how to write). Never print it.
4. Install the nginx site (new file only), `nginx -t`, then `systemctl reload nginx` (reload, not restart). Confirm the chat vhost still serves (curl -sk https://chat.int.example.internal/health from .44 -> 200) before and after.
5. ufw: allow 8443/tcp from .166 and .167 only.
6. Verify from .44 itself only what you can (curl with --resolve to 127.0.0.1 is blocked by allowlist? note it); full verification will run from owui-a once built — write the exact curl list for that.
Rollback steps written down.

Do NOT do the ops-broker relay/chroot change in this phase (it moves a live socket); that happens at cutover.

Deliverable: C:/Users/labadmin/Scripts/owui-ha/out/p2-kimi-ingress.md. Message coordinator labadmin-7e when done.
