# Phase 3 brief: prepare owui-a and owui-b (Kimi, session labadmin-6c)

AUTHORITY: James approved the build (OP #1055). Changes allowed ONLY on owui-a (.166) and owui-b (.167), plus read-only on .44 and Vault writes under creds/apps/openwebui/*. 00-COMMON rules 3-6 apply. Keep a "Commands as run" section (secrets as <placeholders>) for the human install guide.

Do NOT start the Open WebUI container yet (the rehearsal starts it against migrated data). Do NOT touch chat DNS, the UDM record, Cloudflare, or the ops-broker socket on .44.

1. Certificates: put BOTH existing certs on both nodes (chat.int req 198, chat.example.com req 238) with chain, key 0600 root, same paths as .44. Copy from .44 over SSH without the key ever touching this Windows box or a log (pipe ssh .44 'sudo cat' | ssh node 'sudo tee' >/dev/null, or scp via /dev/stdin). Verify by modulus hash match, not by printing.
2. Open WebUI config files: /etc/open-webui/open-webui.env built from today's .44 env (same values for KEEP vars incl. WEBUI_SECRET_KEY and OAuth/LDAP secrets — copied host to host, never printed) plus the NEW/CHANGED vars from configs/compose/owui-app/open-webui.env.template, DB/Redis passwords from Vault creds/apps/openwebui/ha-db (Henry is creating it now — wait for it), /etc/open-webui/node.env per node. Same CA bundle mounts as .44. Install compose.yaml + open-webui.service but leave the service disabled and stopped. `docker compose config -q`. Pre-pull the pinned image digest.
3. NFS: fstab line from configs/compose/owui-app/fstab.owui-uploads, mount /srv/owui-uploads (Henry is exporting it now — wait), verify a file written on owui-a is visible on owui-b.
4. jar-samples: copy the 327 MB jar read-only to /srv/owui-samples/jar-samples on both nodes (host to host from .44), sha256 match.
5. nginx (both vhosts), haproxy, keepalived, sysctl ip_nonlocal_bind from configs/; nginx -t, haproxy -c; ufw per PPSM (443 from LAN + .84/.85, 8080 from .166/.167 only, VRRP proto 112 between nodes). Start keepalived + haproxy + nginx. Verify VIP .169 sits on owui-a, fails to owui-b when you stop keepalived on owui-a, and returns. (No chat DNS points at it yet, so this is safe.) haproxy will show backends down because Open WebUI isn't running — expected.
6. From owui-a run your :8443 curl list against ollama-1 (all 8 sidecars + Ollama): record status codes. Also TCP check 11434 to .50.220, .50.221, .50.20 from both nodes.

Deliverable: C:/Users/labadmin/Scripts/owui-ha/out/p3-kimi-app.md. Message coordinator labadmin-7e when done or blocked.
