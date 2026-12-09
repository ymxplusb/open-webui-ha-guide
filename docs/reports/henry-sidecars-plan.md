# #1055: sidecar access plan for owui-a/owui-b (DRAFT, files only, nothing deployed)

Seat t1y. Builds on `out/henry-sidecars.md`. Labels: **[V]** verified read-only on .44 on 2026-11-23, **[I]** inferred, **[G]** design choice.

## Files drafted
| File | Goes to | What |
|---|---|---|
| `configs/ollama1/nginx-owui-sidecars.conf` | .44 `/etc/nginx/sites-available/owui-sidecars` | One TLS listener `10.1.0.44:8443` (`owui-sidecars.int.example.internal`), nginx allowlist `OWUI_A_IP`/`OWUI_B_IP`, 8 locations |
| `configs/ollama1/ufw-owui-sidecars.txt` | .44 | 2 ufw rules: 8443 from each node |
| `configs/ollama1/ops-relay-ollama1.md` | .44 | relay user, broker socket drop-in, sshd Match block with chroot, the 2 authorized_keys lines |
| `configs/owui-node/owui-ops-relay.service` | owui-a and owui-b | `ssh -N -L` unix-socket relay unit |

## 1. nginx ingress, summary
- Facts behind it [V]: nginx 1.24.0 on .44. No OpenAPI spec (wazuh, mcpo, both terminals) has a `servers` entry, so path prefixes are safe. Wazuh returns 403 unless Host is loopback and Origin is absent. Ghidra's MCP SDK enforces a loopback Host allowlist (`GHMCP_ALLOWED_HOSTS` exists, but we don't need it). JADX has no key stored in Open WebUI.
- Every location sets `Host 127.0.0.1:<port>`. Origin is stripped for Ollama, Wazuh, Ghidra, JADX and Veeam. SSE and WebSocket are handled (buffering off, Upgrade map, 900 s timeouts, matching the chat vhost). Unknown paths return 404.
- **JADX auth:** `map $http_authorization` against a root-only include file `/etc/nginx/owui-sidecars/jadx-bearer.map`, rendered from Vault (**live: `creds/apps/openwebui/sidecars` field `jadx_bearer`**, moved from the proposed kv path 2026-11-24). The request gets 401 without it, and the header is stripped before reaching JADX.
- TLS key: Vault (**proposed `kv/openwebui/sidecars/tls`**), cert issued by int-EXAMPLE-CA. Needs DNS A `owui-sidecars.int.example.internal` → .202.44.
- Two allowlist layers: nginx `allow`/`deny`, plus ufw source rules.
- HTTP/1.1 only on this listener [G]: the clients are the Open WebUI backend, and HTTP/2 adds nothing for SSE/WebSocket upstreams.

## 2. ops-broker relay, summary [G]
- On **owui-a/b**: `owui-ops-relay.service` runs as an unprivileged user and holds `ssh -N -L /run/owui-ops-relay/broker.sock:/run/broker.sock owui-ops-relay@10.1.0.44`. The node and container contract is a bind mount, **`-v /run/owui-ops-relay:/app/backend/data/ops-socket`**, so the Tool's hardcoded path still works with no Tool edit. **The compose/unit seat (tars-a) must add that mount.**
- On **.44**: user `owui-ops-relay`; broker socket moved to `/srv/owui-ops-relay/run/broker.sock` (0660 root:owui-ops-relay). sshd `Match User owui-ops-relay`: `AllowStreamLocalForwarding local`, `AllowTcpForwarding no`, no TTY/agent/X11/tunnel, `ForceCommand nologin`, and **`ChrootDirectory /srv/owui-ops-relay`**.
- authorized_keys: one ECDSA P-384 key per node (FIPS-safe), `from="<that node's IP>"`, `no-pty,no-agent-forwarding,no-X11-forwarding,no-user-rc,permitopen="127.0.0.1:1",permitlisten="127.0.0.1:1",command="/usr/sbin/nologin"`. Private keys go to Vault (**proposed `kv/openwebui/ops-relay/owui-a|owui-b`**).
- **Restrictions you'd expect but don't exist:** `restrict` can't be used, because it disables streamlocal too. `permitopen` and `PermitOpen` don't apply to unix sockets, and OpenSSH 9.6 has no per-key socket allowlist. **The chroot is what limits the relay to the broker socket** [I: must be tested on .44 by trying to forward to `/run/dbus/system_bus_socket` and seeing it fail].
- Cutover: broker.py serves fd 3 only [V], so the socket lives at one path at a time. Flip the drop-in when Open WebUI on .44 stops.

## 3. Stored Open WebUI URLs: old → new (Admin > Settings; no vendor patch)
Base for all new URLs: `https://owui-sidecars.int.example.internal:8443`

| # | Stored setting [V] | Name | Old URL (path) | New URL (path) | Key / auth change |
|---|---|---|---|---|---|
| 1 | `tool_server.connections[7]` (openapi) | Burp Suite | `http://127.0.0.1:8790` (`openapi.json`) | `https://owui-sidecars.int.example.internal:8443/burp` (`openapi.json`) | none (same mcpo bearer) |
| 2 | `tool_server.connections[12]` (openapi) | Wazuh | `http://127.0.0.1:8765` (`openapi.json`) | `…:8443/wazuh` (`openapi.json`) | none (same bridge bearer) |
| 3 | `tool_server.connections[13]` (mcp) | Ghidra | `http://localhost:1351/mcp` | `…:8443/ghidra/mcp` | none (same GHMCP_API_KEY) |
| 4 | `tool_server.connections[14]` (mcp) | JADX | `http://localhost:8650/mcp` | `…:8443/jadx/mcp` | **set key** = Vault `creds/apps/openwebui/sidecars` field `jadx_bearer` (auth_type already `bearer`, key empty today) |
| 5 | `tool_server.connections[16]` (mcp) | Veeam Bunker | `http://127.0.0.1:8794/mcp` | `…:8443/veeam/mcp` | none (same MCP_TOKENS entry) |
| 6 | `terminal_server.connections[0]` | Coding Workspace | `http://127.0.0.1:8128` (`/openapi.json`) | `…:8443/term/coding` (`/openapi.json`) | none |
| 7 | `terminal_server.connections[1]` | Antigravity Workspace | `http://127.0.0.1:8129` (`/openapi.json`) | `…:8443/term/antigravity` (`/openapi.json`) | none |

The other 12 tool servers already use network URLs and don't change.

### Ollama base URLs (`ollama.base_urls`, which overrides the env file) [V]
| Index | Old | New | Note |
|---|---|---|---|
| 0 | `http://127.0.0.1:11434` | `https://owui-sidecars.int.example.internal:8443/ollama` | via the ingress. Direct `http://10.1.0.44:11434` would also work, since 11434 is already open to 10.1.0.0/16, but sends prompts in clear text over the VLAN |
| 1 | `http://10.1.2.220:11434` | unchanged | owui-a/b → Home LAN: inter-VLAN and host firewall not checked |
| 2 | `http://10.1.2.221:11434` | unchanged | same |
| 3 | `http://10.1.2.20:11434` | unchanged (**James's call: keep or disable**) | luna-gpu sleeps and wakes only by magic packet, so expect timeouts during model listing |

Also set the env file's `OLLAMA_BASE_URLS` to the same 4 values (today it has 3), so a reset or fresh node doesn't drift from the DB [G].
Per-connection `ollama.api_configs` (index-keyed "0" to "3") carry over with the URLs; keep the order identical [I].

## 4. jar-samples/
- **What uses it [V]:** only the Open WebUI Tool **`graylog_jars`** ("Graylog jar inventory"). `jar_inventory()` defaults to `/app/backend/data/jar-samples/graylog-plugin-enterprise-7.2.2.jar`, and it rewrites the `/srv/reverse-engineering/samples/...` path to that. `read_entry()` takes any path. `list_dir()` defaults to `/srv/reverse-engineering/samples/graylog`, which isn't mounted into the container, so **that default is already broken today**.
- **Contents [V]:** one file, `graylog-plugin-enterprise-7.2.2.jar`, 327,351,082 bytes. A byte-identical-sized copy is at `/srv/reverse-engineering/samples/graylog-plugin-enterprise-7.2.2.jar` on .44, where Ghidra and JADX work.
- **Where it should live [G]:** not in the per-node data dir, and not in MinIO, because the Tool opens a local path with `zipfile`. It's also licensed Graylog Enterprise code, so keep it off shared object storage. Recommendation:
  1. On owui-a and owui-b, place it at `/srv/owui-samples/jar-samples/` (root, read-only). Copy it from .44 and check its sha256 against the .44 copy.
  2. Add `-v /srv/owui-samples/jar-samples:/app/backend/data/jar-samples:ro` to the container (tars-a seat). The Tool path is unchanged.
  - Alternative: retire `graylog_jars`. JADX and Ghidra on .44 (now reachable via the ingress) cover the same jar from `/srv/reverse-engineering`. James's call.
  - Separately, `list_dir`'s broken default is pre-existing and not caused by the move. Leave it, or fix the Tool's `BASE` to `/app/backend/data/jar-samples` (our Tool, not vendor code).

## 5. Must prove before go-live (Phase 2)
1. `nginx -t` on .44. From owui-a, curl each location: 200/401 as expected, 403 from the wrong source IP, and 401 on `/jadx/` without the bearer.
2. sshd chroot test: forwarding to the broker works and forwarding to `/run/dbus/system_bus_socket` fails. `sshd -t` before reload.
3. Each Open WebUI tool: one real call per tool server and per terminal from each node, including a terminal session, which exercises WebSocket.
4. Whether `oidc-ca-bundle.crt` includes int-EXAMPLE-CA, or whether int-EXAMPLE-CA must be appended on the nodes.
5. Whether `vbr_mcp` checks Host (the Host rewrite already covers it either way).

DONE C:\Users\labadmin\Scripts\owui-ha\out\henry-sidecars-plan.md
