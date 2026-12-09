# OP #1055 — Edge / front door discovery (seat t1y, brief kimi-t1r-edge)

Collected 2026-11-23, read-only on every host. No secret values below; Vault paths and env var names only.
Labels: **[V]** = verified live today, **[I]** = inference / not proven.

## Bottom line

> **UPDATED 2026-11-24, see section 10 (supersedes the cutover/rollback in sections 7-8).** Since OP1052 (session labadmin-2d) there are
> **TWO internal DNS records and TWO certs**: DC1 A `chat.int` -> VIP **and** UDM A `chat.example.com` -> VIP (.202.169).

The public route already reaches the origin **by hostname** (`https://chat.int.example.internal`), not by IP.
Cloudflare (tunnel, DNS, Access), Keycloak and the Open WebUI URL env stay unchanged, **provided**
the new nginx on the VIP path meets the origin requirements in sections 6 and 10.

---

## 1. Cloudflare

| Item | Value | |
|---|---|---|
| Zone | example.com, id `<CF_ID_3>`, Free plan, active | [V] |
| Public DNS | `chat.example.com` CNAME -> `<CF_TUNNEL_ID>.cfargotunnel.com`, proxied | [V] |
| Control check | `codex.example.com` resolves to the same tunnel (known object found, so the token is not under-scoped) | [V] |
| `chat.int` in public zone | none (0 records) — correct | [V] |
| Tunnel | `example-tunnel` id `<CF_TUNNEL_ID>`, status healthy | [V] |
| Management | **Remotely managed**: `remote_config: true`, `config_src: cloudflare`, ingress version **51** (34 rules). `/etc/cloudflared/config.yml` is NOT the source of truth (see memory `feedback-cloudflare-tunnel-ingress-is-remote`) | [V] |
| Connectors | tunnel1 **10.1.0.84** + tunnel2 **10.1.0.85**, `cloudflared.service` active, cloudflared 2026.11.0, 4 edge connections each (8 total, ord colos). Both hosts logged `Updated to new configuration version=51` | [V] |

**Exact ingress rule** (from the API and from both connectors' logs, identical):

```json
{ "hostname": "chat.example.com",
  "service":  "https://chat.int.example.internal",
  "originRequest": {
    "caPool":           "/etc/cloudflared/wazuh-origin-ca.crt",
    "originServerName": "chat.int.example.internal" } }
```

- No `noTLSVerify` — **TLS to the origin is verified** against `caPool`. [V]
- No `httpHostHeader` — the Host header sent to the origin is the public one, `chat.example.com`. [V by config; nginx access log referer shows `https://chat.example.com/...` from .84/.85]
- `caPool` file (same sha256 `e6c16a47…9c983` on both connectors) contains ONE cert: **int-EXAMPLE-CA** root (subject = issuer = `DC=com,DC=example,DC=int,CN=int-EXAMPLE-CA`). The "wazuh" filename is historical. [V]
- No other ingress rule points at `chat.int`. [V]

**Access application** [V]: `Open WebUI`, id `dfa9d12c-e918-4d22-88f5-d0b0c7ed0532`, self_hosted, destination
`chat.example.com`, session 24h. Policies in order: Bypass James WAN IPs (reusable `327e0121`, OP1030),
Entra ID, Personal Email, BRX email, Gov Email, MMC Government Email (all allow, reusable). No wildcard
`*.example.com` app. (53 Access apps total; `git`/`graph` found as control objects.)

**WAF / rules** [V]: custom firewall rules = 2, neither mentions chat (AppServer JFFT ingest skip, Azure skip).
Transform = 1 disabled NiFi-Registry rewrite. No zone entrypoint for ratelimit / managed / config / redirect /
cache / origin rules (404 = none configured). **Nothing chat-specific at the WAF.**

## 2. Connector -> DevNet reachability

- From tunnel1 and tunnel2: TCP `10.1.0.44:443` **OPEN**. [V]
- The connectors are already on DevNet (.202.84/.85) — same /24 as the new VMs, so no inter-VLAN firewall hop. [V for subnet; I for VIP since the VIP does not exist yet]
- The .44 nginx access log shows 1228 recent requests from .84/.85 (721 / 507) — both connectors carry chat traffic today. [V]
- Resolvers: tunnel1 uses 10.1.0.5 + .16 (current .16); tunnel2 uses .5 + .202.1 (UDM). Both resolve `chat.int` -> .202.44 today. [V] tunnel2's second resolver is the UDM, which forwards to the DCs. [I]

## 3. Internal DNS (DC1 10.1.0.5)

| Record | Value | TTL | |
|---|---|---|---|
| `chat.int.example.internal` | **A 10.1.0.44**, static (no timestamp) | **1 h** (01:00:00) | [V] |
| Reverse `44.202.168.192.in-addr.arpa` | PTR `ollama-1.int.example.internal.` (belongs to ollama-1, **not** chat) | 1 h | [V] |
| DC2 (.16) | same A 10.1.0.44; zone `int.example.internal` is AD-integrated (replicates) | | [V] |

No PTR exists for chat. The .44 PTR must stay ollama-1, because ollama-1 keeps Ollama and the MCPs.

## 4. Keycloak — realm `devnet`, client `openwebui-devnet` (Keycloak VM .202.43, read from its Postgres)

| Field | Value | |
|---|---|---|
| enabled / public | true / false (confidential) | [V] |
| baseUrl | `https://chat.example.com/` | [V] |
| Redirect URIs | `https://chat.int.example.internal/oauth/oidc/callback`, `https://chat.example.com/oauth/oidc/callback` | [V] |
| Web origins | none | [V] |
| PKCE | S256 | [V] |
| Post-logout / front/back-channel logout URLs | none set | [V] |

Both hostnames are present and **nothing is IP-bound**. No Keycloak change needed. Client secret: Vault
`creds/apps/keycloak/clients/openwebui-devnet` (the new nodes need it in their env; not read here).

Open WebUI env on .44 (`/etc/open-webui/open-webui.env`, only non-secret keys read) [V]:
`WEBUI_URL=https://chat.example.com`, `OPENID_REDIRECT_URI=https://chat.example.com/oauth/oidc/callback`,
`OPENID_PROVIDER_URL=https://keycloak.example.com/realms/devnet/.well-known/openid-configuration`,
`OAUTH_CLIENT_ID=openwebui-devnet`, `ENABLE_OAUTH_PERSISTENT_CONFIG=false`, `WEBUI_SESSION_COOKIE_SECURE=true`,
`WEBUI_SESSION_COOKIE_SAME_SITE=lax`. All are hostname-based, so the new nodes copy them unchanged. The public
issuer means the new nodes must resolve and reach `keycloak.example.com` (the Cloudflare edge) for discovery and
the token exchange, as .44 does today. [I: same egress path as .44]

## 5. TLS cert and Host handling on .44 nginx

- vhost: `/etc/nginx/sites-enabled/chat` -> `sites-available/chat`, the **only** enabled vhost. [V]
- Cert `/etc/nginx/ssl/chat.int.example.internal.crt` (key alongside, `.key`): subject `CN=chat.int.example.internal`, issuer **int-EXAMPLE-CA**, SAN **only** `DNS:chat.int.example.internal`, notAfter **2027-10-15 22:09:13 GMT**, serial `7D000000C6790243A34810FF4C0000000000C6` (CA RequestId 198). s_client with SNI chat.int verifies OK. [V]
- `server_name chat.int.example.internal` on both :80 and :443. [V]
- **Tunnel traffic arrives with `Host: chat.example.com`**, which no `server_name` matches. It is served only because this is the sole (implicit default) :443 server. [V config + log; mechanism = standard nginx default-server behaviour]
- Host-dependent logic in the vhost (must be carried over verbatim) [V]:
  - `location = /oauth/oidc/login`: GET with Host chat.int -> 302 `https://chat.example.com$request_uri` (OP1041).
  - `location /`: top-level GET document (`Sec-Fetch-Dest: document`) on chat.int -> 302 to the public host (OP1051).
  - `proxy_set_header Host $host` (Open WebUI sees the real public/int host), websocket upgrade, `proxy_buffering off`, 900 s timeouts, 100m body, HSTS, nosniff, CSP `frame-ancestors 'self'` + cortex-ai/cortex-1/cortex-2 (int) + cortex-1 (public).
  - `X-Forwarded-For $remote_addr`: today that is the tunnel IP for public traffic. Behind haproxy it becomes the haproxy IP unless haproxy is TCP passthrough or sends PROXY protocol. [I — design choice for the LB seat]
- ufw on .44: 80,443 from 10.1.5.0/16 and 10.0.0.0/8. [V]

## 6. Origin requirements the new VIP path must meet (prerequisites, before the cutover)

1. **Cert**: issued by **int-EXAMPLE-CA**, SAN includes `chat.int.example.internal`, so it passes cloudflared's `caPool` + `originServerName` verification and internal browsers. Same cert on both nodes (or one per node, each with that SAN). Adding `chat.example.com` to the SAN is optional (cloudflared sends SNI chat.int).
2. **Host**: the :443 server must answer `Host: chat.example.com` **and** `Host: chat.int.example.internal`. Make it `default_server` or list both names. Do not rely on "only vhost" by accident.
3. **Vhost parity**: copy the OP1041/OP1051 redirects, CSP, websocket, buffering and timeouts exactly.
4. **Firewall on owui-a/b (and the VIP)**: allow 443 (and 80) from 10.1.0.84 and .85 at minimum; keep today's 10.1.0.0/16 + 10/8 rule for internal users and CORTEX iframes.
5. Pre-check before the flip (read-only, from tunnel1 and tunnel2):
   `curl -sS --resolve chat.int.example.internal:443:<VIP> --cacert /etc/cloudflared/wazuh-origin-ca.crt -H 'Host: chat.example.com' https://chat.int.example.internal/api/version`
   must return 200 with TLS verified. Repeat with `Host: chat.int.example.internal`.
6. Check the Codex Registry before claiming the VIP address (memory `feedback-check-the-registry-before-claiming-an-ip`).

## 7. Cutover change list (from -> to)

| # | When | Where | Change | From | To |
|---|---|---|---|---|---|
| 1 | T-24h | DC1 (replicates to DC2) | TTL of A `chat.int.example.internal` | 1 h | 5 min |
| 2 | T-0 | DC1 | A `chat.int.example.internal` | 10.1.0.44 | `<VIP>` |
| 3 | T-0 | DC1 + DC2 | Clear the DNS server cache (`Clear-DnsServerCache`), and on the UDM if it caches | — | — |
| 4 | T-0 | tunnel1 then tunnel2, one at a time | Restart `cloudflared` so long-lived origin connections (websockets, keepalive) to .44 drop and re-resolve; wait for 4 healthy connections before the second host | — | — |
| 5 | T-0 | DC1 | (optional) add PTR `<VIP last octet>.202.168.192.in-addr.arpa` -> `chat.int.example.internal.` | none | new PTR |
| 6 | T+0 | — | Verify: `getent hosts chat.int.example.internal` on .84/.85 = VIP; public login via Keycloak at `https://chat.example.com`; internal chat.int redirect; CORTEX iframe; websocket chat; nginx log on owui-a/b shows .84/.85 sources; .44 nginx log shows no new tunnel hits | | |
| 7 | after soak | DC1 | TTL | 5 min | 1 h |

**No change** to: Cloudflare tunnel ingress (stays `https://chat.int.example.internal`, v51), the Cloudflare
CNAME, the Access app, WAF, the Keycloak client, `WEBUI_URL` / `OPENID_REDIRECT_URI`, or the .44 PTR.

Step 4 [I]: cloudflared re-resolves on new origin connections, but existing keepalive and websocket connections to
.44 persist until they close. A rolling restart (or stopping .44 nginx) ends the split. A restart briefly drops one
connector's edge connections; the other carries the traffic.

## 8. Rollback (to -> from)

| # | Where | Change | From | To |
|---|---|---|---|---|
| 1 | DC1 | A `chat.int.example.internal` | `<VIP>` | 10.1.0.44 |
| 2 | DC1 + DC2 (+UDM) | Clear the DNS cache | | |
| 3 | tunnel1 then tunnel2 | Rolling restart of `cloudflared` | | |
| 4 | DC1 | Remove the VIP PTR if added | new PTR | none |
| 5 | .44 | Requires the old stack to still be **running and untouched** (nginx vhost, cert, open-webui.service, `/var/lib/open-webui`). Do not decommission .44's Open WebUI until the soak passes | | |

Rollback caveat [I]: chats, users or files created on the new Postgres/MinIO stack after the cutover do **not**
exist in .44's SQLite. Rolling back loses them unless they are migrated back (migration seat's scope).

## 9. Risks / notes

- If anyone later "fixes" the tunnel rule to an IP, or adds `noTLSVerify`, the hostname-based cutover breaks or weakens. Keep it hostname + caPool.
- The int-EXAMPLE-CA root in the caPool is the only CA trusted for this route; a cert from any other issuer fails at the edge with 502.
- The Bypass policy `327e0121` means James's WAN IPs reach chat.example.com without Access MFA (existing, OP1030). The cutover doesn't change that.
- Nothing was left on any remote host; no scratch files were created remotely.

---

## 10. Update 2026-11-24: LAN split-DNS for the public name (OP1051/OP1052, session labadmin-2d)

Re-checked live, read-only, by seat t1y at ~02:50 UTC. **This section supersedes the change list in section 7 and the rollback in section 8.**

### What changed on the edge [V]
| Item | Now |
|---|---|
| UDM static DNS | A `chat.example.com` -> **10.1.0.44**, UDM record id `<CF_DNS_RECORD_ID>` (from the coordinator; answer verified: `dig @10.1.0.1` -> `.44`, **TTL 0**) |
| DC1/DC2 | no `example.com` zone (only `int.`, `en.`, `_msdcs.int.`). They **forward** to 10.1.0.1 -> 10.1.2.1 -> 1.1.1.1 -> 8.8.8.8, so `@.5`/`@.16` also answer `.44` via the UDM. **The UDM record is the one source for LAN clients.** If both UDM forwarders fail, the DCs fall back to public DNS, so clients go via Cloudflare/tunnel: degraded but working |
| .44 nginx | 2nd vhost `/etc/nginx/sites-available/chat-public` (`server_name chat.example.com`, 443 only), cert `/etc/nginx/ssl/chat.example.com.{crt,key}`, int-EXAMPLE-CA **RequestId 238**, SAN `chat.example.com`, notAfter **2027-11-24 02:18 GMT**. Same OP485/1041/1051 logic as `chat` |
| chat.int `location /` | 302s top-level `GET` document loads to `https://chat.example.com` (OP1051; already described in §5) |
| Tunnel path | unchanged. Simulated from tunnel1 with the tunnel's caPool: SNI `chat.int` + `Host: chat.example.com` -> **200**, ssl_verify 0. The TLS handshake uses the chat.int cert and the request is routed by Host to the chat-public block. `Host: chat.int` + `Sec-Fetch-Dest: document` -> 302 to the public name |
| cloudflared | unaffected by the UDM record: it resolves `chat.int.example.internal` (the service URL), not the public name |

### Origin requirements (adds to section 6)
- **Both certs on BOTH nodes**, int-EXAMPLE-CA, keys root 0600, at the live paths:
  - `/etc/nginx/ssl/chat.int.example.internal.{crt,key}`: CA RequestId 198, to 2027-10-15. Serves chat.int **and every tunnel request** (SNI chat.int)
  - `/etc/nginx/ssl/chat.example.com.{crt,key}`: CA RequestId 238, to 2027-11-24. Serves LAN browsers on the public name
  - Copy cert+key from .44 (secret handling: script by file, key alone on stdin, never printed), or re-issue with SAN for each name.
- nginx: **two 443 server blocks**, mirrored exactly in `configs/nginx-chat.conf` (updated 2026-11-24, byte-identical to live
  apart from `proxy_pass -> owui_haproxy` and `default_server` on the chat.int block; proven by an undo-diff).
- ufw on the nodes: 443 from LAN clients is now required for the public name too. Already covered by `10.1.5.0/16` + `10.0.0.0/8`.

### Cutover change list (REPLACES section 7)
| # | When | Where | Change | From | To |
|---|---|---|---|---|---|
| 0 | before | owui-a/b | Pre-check from tunnel1 AND from a LAN client, against the VIP: `curl --resolve chat.int.example.internal:443:10.1.0.169 --cacert <int-EXAMPLE-CA> -H 'Host: chat.example.com' https://chat.int.example.internal/health` and `curl --resolve chat.example.com:443:10.1.0.169 --cacert <int-EXAMPLE-CA> https://chat.example.com/health` -> 200 both; also `Host: chat.int` + `Sec-Fetch-Dest: document` -> 302 | | |
| 1 | T-24h | DC1 | TTL A `chat.int.example.internal` | 1 h | 5 min |
| 2 | T-0 | DC1 | A `chat.int.example.internal` | 10.1.0.44 | **10.1.0.169** |
| 3 | T-0 | **UDM** | static DNS record id `<CF_DNS_RECORD_ID>`, A `chat.example.com` (TTL 0, so no lowering needed) | 10.1.0.44 | **10.1.0.169** |
| 4 | T-0 | DC1 + DC2 | `Clear-DnsServerCache` (they cache forwarded answers too) | | |
| 5 | T-0 | tunnel1 then tunnel2 | rolling `systemctl restart cloudflared` (drop keepalive/WebSocket origin conns to .44), 4 healthy connections before the next | | |
| 6 | T-0 | DC1 | optional PTR `169.202.168.192.in-addr.arpa` -> `chat.int.example.internal.` | none | new |
| 7 | T+0 | | Verify: `getent hosts` on .84/.85 (chat.int -> .169); `dig @10.1.0.1 chat.example.com` -> .169; LAN browser on chat.example.com (cert = RequestId 238 cert, Keycloak login); public login through Cloudflare; chat.int document -> 302; CORTEX iframe; WebSocket chat; owui-a/b access logs show .84/.85 **and** LAN client IPs; .44 access log goes quiet | | |
| 8 | after soak | DC1 | TTL | 5 min | 1 h |

Steps 2 and 3 should happen within the same minute. A mix (chat.int on the VIP, public on .44, or the reverse) still works, because
both stacks serve both names, but the OIDC session cookie lives on the public host (OP1041). A browser whose public name still points
at .44 stays on the old stack and its old sessions until step 3.

### Rollback (REPLACES section 8)
| # | Where | Change | From | To |
|---|---|---|---|---|
| 1 | UDM | record `<CF_DNS_RECORD_ID>-…` A `chat.example.com` | .169 | 10.1.0.44 |
| 2 | DC1 | A `chat.int.example.internal` | .169 | 10.1.0.44 |
| 3 | DC1 + DC2 | `Clear-DnsServerCache` | | |
| 4 | tunnel1 then tunnel2 | rolling cloudflared restart | | |
| 5 | DC1 | remove the .169 PTR if added | | |
| 6 | .44 | requires `chat` **and** `chat-public` vhosts, both certs, and Open WebUI on .44 untouched until the soak passes | | |
Data caveat unchanged: content created on the new stack after cutover is not in .44's SQLite.

---

## 11. Drafts aligned with BUILD-PLAN (coordinator, 2026-11-24): files only, no host touched

Vendor facts checked against Open WebUI **v0.13.4** source (raw.githubusercontent.com, tag v0.13.4; copies in `scratch/t1y/vendor/`):
`/health` main.py:3124 = static `{'status': True}`; `/ready` main.py:3129 = 503 until `startup_complete`, 503 on async DB ping
failure, 503 on Redis PING failure, else 200; `ENABLE_DB_MIGRATIONS` env.py:151 (default true, used config.py:80);
`PGVECTOR_CREATE_EXTENSION` config.py:641 (default true, used pgvector.py:117).

| # | File | Change | Why |
|---|---|---|---|
| 11.1 | `configs/haproxy.cfg` | backend `http-check` URI `/health` -> **`/ready`** (comment explains) | BUILD-PLAN "check /ready". `/health` is static, so haproxy would send users to a node still running alembic at startup, or one cut off from Postgres/Redis. Accepted consequence: an owui-db outage marks both backends DOWN, so haproxy answers 503. The app can't work without its DB anyway. |
| 11.2 | `configs/keepalived-owui-{a,b}.conf` | Track script now = `systemctl is-active --quiet nginx && systemctl is-active --quiet haproxy && curl 127.0.0.1:8080/health` (**haproxy check added**, coordinator approved 2026-11-24); still **not** `/ready` | BUILD-PLAN: keepalived must NOT use `/ready`, so a DB outage does not flap the VIP between two equally broken nodes. The haproxy check is local and DB-independent: before, a dead haproxy on the MASTER kept the VIP while nginx returned 502 to everyone. With `weight -60`, a dead haproxy drops owui-a 150 -> 90 < owui-b 100, so the VIP moves. |
| 11.3 | `configs/compose/owui-app/open-webui.env.template` | `ENABLE_DB_MIGRATIONS` **removed** from the common file (comment points to the node files); **added** `PGVECTOR_CREATE_EXTENSION=false`; `FORWARDED_ALLOW_IPS=127.0.0.1,10.1.0.166,10.1.0.167` (was placeholders); header says COMMON + node file wins | BUILD-PLAN lines 8-9, 32, 33 |
| 11.4 | NEW `configs/compose/owui-app/node-owui-a.env` / `node-owui-b.env` | One name each: `ENABLE_DB_MIGRATIONS=true` (a) / `false` (b). Installed as `/etc/open-webui/node.env` 0600 root; check with `docker exec open-webui printenv ENABLE_DB_MIGRATIONS` | Per-node override, as BUILD-PLAN asks. No secrets in them. Rule: a name lives in exactly one of the two files |
| 11.5 | `configs/compose/owui-app/compose.yaml` | `env_file:` is now a list: common file THEN `/etc/open-webui/node.env` (later file wins). Header updated. YAML parses (PyYAML) | That's how the node override takes effect; `docker compose config -q` on the nodes is still on BUILD-PLAN's list |
| 11.6 | `configs/compose/owui-db/initdb/01-openwebui.sh` | Comment only: it said `PGVECTOR_CREATE_EXTENSION=true` was a harmless no-op; now says the app sets false, so this script is the ONLY place `vector` is created | Verified the script runs `CREATE EXTENSION IF NOT EXISTS vector` after `\connect openwebui` (right DB) as the superuser, so `false` is safe |
| 11.7 | `out/kimi-testplan.md` (t1t) | Architecture line: MinIO S3 -> NFS export. §4 title, §4.4 title + note: NFS share, `STORAGE_PROVIDER=local`, no S3. New step 3b: `findmnt` + the file visible on owui-a, owui-b and owui-db. Payload name s3 -> nfs. §5 Drill C: "MinIO on owui-db" -> "NFS share from owui-db". **§7 rollback rewritten: DNS only**: DC1 `chat.int` AND UDM `chat.example.com` (record `<CF_DNS_RECORD_ID>…`) back to .44 in the same minute, flush DC caches, rolling cloudflared restart, plus a pre-check of BOTH names on .44 and a pass check that the tunnel config is still v51. Removed the old step 7.3 "repoint the Cloudflare tunnel ingress from `<VIP>` to .44" (wrong: the tunnel never points at an IP). Sign-off row 7 reworded | BUILD-PLAN D2 (NFS) and the rollback line; `kimi-edge.md` §1/§10. Previous version: `scratch/t1y/kimi-testplan.md.before-s11` |

Still to fix elsewhere (not done here): BUILD-PLAN line 17/20 mention only the DC1 `chat.int` record. They should also name the
**UDM `chat.example.com` record** (§10). Coordinator's file.
