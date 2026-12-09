# OP #1055 — Load-Balancer & VRRP Configuration Design (`owui-a` / `owui-b`)

**Seat:** Henry (`t1h`)  
**Phase:** Phase 1 — Discovery & Drafting Only (Read-Only on Live Hosts)

---

## 1. Verified Facts from Live Host (`ollama-1` / `10.1.0.44`)

All facts below were verified read-only via SSH to `10.1.0.44`:

- **Verified — Current Nginx Vhost (`/etc/nginx/sites-available/chat`, symlinked in `/etc/nginx/sites-enabled/chat`):**
  - `server_name chat.int.example.internal;` (accepts both `chat.int.example.internal` and Cloudflare Tunnel traffic for `chat.example.com` as the sole default vhost on port 443; our new config explicitly lists `server_name chat.int.example.internal chat.example.com;`).
  - **TLS:** `ssl_certificate /etc/nginx/ssl/chat.int.example.internal.crt;`, `ssl_certificate_key /etc/nginx/ssl/chat.int.example.internal.key;`, `ssl_protocols TLSv1.2 TLSv1.3;`. (Updated in target config to `/etc/ssl/owui/chat.crt` and `/etc/ssl/owui/chat.key` per brief).
  - **Security Headers & Limits:**
    - `Strict-Transport-Security "max-age=31536000" always;`
    - `X-Content-Type-Options nosniff always;`
    - `Content-Security-Policy "frame-ancestors 'self' https://cortex-ai.int.example.internal https://cortex-1.int.example.internal https://cortex-2.int.example.internal https://cortex-1.example.com" always;` (OP #485 — allows CORTEX framing and Open WebUI self-preview of `/api/v1/files/*/content`).
    - `client_max_body_size 100m;`
  - **OP #1041 (`location = /oauth/oidc/login`):** Redirects `GET` requests arriving on `chat.int.example.internal` via `302 https://chat.example.com$request_uri` so the `owui-session` OIDC state cookie is set on the canonical public host matching the OIDC callback `redirect_uri`.
  - **OP #1051 (`location /`):** Redirects top-level browser navigations (`chat.int.example.internal:GET:document` via `$http_sec_fetch_dest`) to `https://chat.example.com$request_uri`, while leaving CORTEX iframes, API calls, WebSockets, and MCP/tool requests on `chat.int.example.internal` untouched.
  - **Streaming & WebSocket settings:** `proxy_http_version 1.1`, `Upgrade $http_upgrade`, `Connection "upgrade"`, `proxy_buffering off`, `proxy_read_timeout 900s`, `proxy_send_timeout 900s`.
- **Verified — Open WebUI Health Endpoints on `127.0.0.1:8080`:**
  - `GET /health` returns `HTTP/1.1 200 OK` with `{"status":true}` in ~3.5 ms.
  - `GET /health/db` returns `HTTP/1.1 200 OK` with `{"status":true}` in ~11.3 ms.
- **Verified — Current UFW Rules on `ollama-1`:**
  - `80,443/tcp` allowed from `10.1.5.0/16` (`# open-webui internal`) and `10.0.0.0/8` (`# open-webui vpn`).

---

## 2. Drafted Configuration Files

All configuration files have been drafted to `C:\Users\labadmin\Scripts\owui-ha\configs\`:

1. [`keepalived-owui-a.conf`](file:///C:/Users/labadmin/Scripts/owui-ha/configs/keepalived-owui-a.conf) — VRRP unicast master config (`priority 150`, `state MASTER`, `unicast_src_ip OWUI_A_IP`, peer `OWUI_B_IP`, VIP `VIP/24`).
2. [`keepalived-owui-b.conf`](file:///C:/Users/labadmin/Scripts/owui-ha/configs/keepalived-owui-b.conf) — VRRP unicast backup config (`priority 100`, `state BACKUP`, `unicast_src_ip OWUI_B_IP`, peer `OWUI_A_IP`, VIP `VIP/24`).
3. [`haproxy.cfg`](file:///C:/Users/labadmin/Scripts/owui-ha/configs/haproxy.cfg) — Listens on `127.0.0.1:8081` (and stats on `127.0.0.1:8404`), load-balances across `OWUI_A_IP:8080` and `OWUI_B_IP:8080`.
4. [`nginx-chat.conf`](file:///C:/Users/labadmin/Scripts/owui-ha/configs/nginx-chat.conf) — Listens on `:80` and `:443 ssl http2`, serves both `chat.int.example.internal` and `chat.example.com` with `/etc/ssl/owui/chat.crt|key`, preserves all OP #485 / #1041 / #1051 logic and 900s timeouts, and proxies to `http://127.0.0.1:8081` (`upstream owui_haproxy`). Includes the UFW rule list in the header comment.
5. [`99-owui-vip-sysctl.conf`](file:///C:/Users/labadmin/Scripts/owui-ha/configs/99-owui-vip-sysctl.conf) — Sets `net.ipv4.ip_nonlocal_bind = 1`.

*(Assumption labeled: `interface ens192` is used in `keepalived-owui-{a,b}.conf` as the standard VMware Ubuntu 24.04 primary NIC name; verify with `ip -br link` on the deployed VMs before starting keepalived.)*

---

## 3. Architecture & Design Justifications

### 3.1 Request Chain (`Client -> VIP:443 Nginx -> HAProxy 127.0.0.1:8081 -> owui-a:8080 / owui-b:8080`) vs. Nginx Upstream Alone

We drafted the requested **Nginx -> HAProxy -> Open WebUI** chain and also evaluated whether **Nginx upstream alone** is simpler and equally good:

| Requirement | Nginx + HAProxy (`127.0.0.1:8081`) (Drafted Target) | Nginx OSS Upstream Alone | Winner |
| :--- | :--- | :--- | :--- |
| **Active HTTP Health Checks (`GET /health`)** | **Native & active** (`option httpchk`, `inter 3s fall 3 rise 2`). Detects a hung container before any user request hits it. | **Passive only** in Nginx Open Source (`max_fails` / `fail_timeout` only triggers when a real user request fails). | **Nginx + HAProxy** |
| **Session Stickiness behind Cloudflare Tunnel** | **Native HTTP cookie insertion** (`cookie OWUISRV insert indirect nocache httponly`) + `balance source` fallback. | Nginx OSS lacks `sticky cookie` (requires Nginx Plus). `ip_hash` pins **all** Cloudflare Tunnel users to a single node because all tunnel requests arrive from 1–2 `cloudflared` connector IPs. | **Nginx + HAProxy** |
| **Observability & Drain Operations** | Built-in localhost stats page (`127.0.0.1:8404/stats`) and runtime UNIX socket (`/run/haproxy/admin.sock`) for zero-drop maintenance drains (`set server owui_back/owui-a state drain`). | Requires editing config and `nginx -s reload` to drain a node; minimal upstream metrics in Nginx OSS. | **Nginx + HAProxy** |
| **Simplicity / Moving Parts** | 2 daemons on the data path (`nginx` + `haproxy`), 1 extra localhost TCP hop (`<0.1 ms`). | 1 daemon (`nginx`). | **Nginx Alone** |

**Recommendation:** **Keep the Nginx -> HAProxy chain (as drafted).** While Nginx upstream alone has one fewer daemon, Nginx Open Source cannot do active `/health` checks or cookie-based stickiness. Because external users arrive via `cloudflared` connectors (sharing the connector's source IP), Nginx `ip_hash` would fail to balance external traffic across `owui-a` and `owui-b`, whereas HAProxy's `cookie OWUISRV insert indirect nocache` cleanly pins each individual browser session for Socket.IO handshakes and OIDC state cookies while distributing users across both VMs.

### 3.2 Stickiness Strategy in HAProxy (`cookie` + `balance source`)
- **Primary (`cookie OWUISRV insert indirect nocache httponly`):** Even when Open WebUI is configured with `WEBSOCKET_MANAGER=redis` and shared Postgres, Socket.IO upgrades start with HTTP long-polling requests before upgrading to a WebSocket (`Connection: upgrade`), and OIDC login uses short-lived state cookies (`owui-session`). Cookie stickiness guarantees a browser never flips between `owui-a` and `owui-b` mid-handshake, and works cleanly through Cloudflare Tunnel where source IPs are concentrated on the tunnel connectors.
- **Fallback (`balance source` with `hash-type consistent`):** Non-browser clients (API scripts, CORTEX backend calls) that do not persist the `OWUISRV` cookie are consistently routed by their internal source IP.

### 3.3 Keepalived Health Check & `nopreempt` Considerations
- **Health Track Script (`chk_owui_stack`):** Runs every 2 seconds and verifies `systemctl is-active --quiet nginx && curl -fsS --max-time 2 http://127.0.0.1:8080/health >/dev/null`.
  - Why check **both** local Nginx and local Open WebUI `:8080/health`? If `owui-a`'s local Open WebUI container goes down while Nginx/HAProxy stay up, HAProxy could hair-pin traffic over the network to `owui-b:8080`, adding an unnecessary network hop. Subtracting `weight -60` drops `owui-a`'s effective priority from `150` to `90` (below `owui-b`'s `100`), shifting the VIP directly to `owui-b` if `owui-a`'s local app container or Nginx fails.
  - If desired, the track script can also check HAProxy (`systemctl is-active --quiet haproxy`) or swap `127.0.0.1:8080/health` for `127.0.0.1:8081/health` so the entire local proxy chain (`nginx` + `haproxy` + at least one backend) is validated end-to-end.
- **`nopreempt` Trade-off:**
  - **With preemption (default in draft: `owui-a` `state MASTER` prio 150, `owui-b` `state BACKUP` prio 100):** `owui-a` is deterministic primary. When `owui-a` recovers after a reboot or container restart (`rise 2` = 4 seconds healthy), it reclaims the VIP. Downside: reclaiming the VIP resets active TCP/WebSocket connections a second time.
  - **With `nopreempt` (commented option in both configs, requiring `state BACKUP` on both nodes):** After failover to `owui-b`, the VIP stays on `owui-b` even after `owui-a` recovers, preventing a second WebSocket/streaming interruption during daytime recovery. Operators can manually fail back during maintenance via `systemctl restart keepalived` on `owui-b`.

---

## Edge review (Kimi)

Reviewer: seat t1y (edge brief `kimi-t1r-edge`, findings in `out/kimi-edge.md`), 2026-11-23. Files only; no host touched.
Compared against: the live .44 `/etc/nginx/sites-enabled/chat` (read today) and the four edge conditions
(int-EXAMPLE-CA cert with SAN chat.int; answer Host chat.example.com; OP1041/1051 + CSP parity; 443 from .84/.85).
Originals of the two edited files: `scratch/t1y/nginx-chat.conf`, `scratch/t1y/haproxy.cfg`.

**Matches live, no change:** OP1041 `/oauth/oidc/login` redirect; OP1051 `Sec-Fetch-Dest: document` redirect; CSP
`frame-ancestors` list (OP485) character-for-character; HSTS, nosniff, `client_max_body_size 100m`; websocket upgrade,
`proxy_buffering off`, 900 s timeouts; `Host $host`, `X-Real-IP`, `X-Forwarded-For $remote_addr`, `X-Forwarded-Proto`;
TLS 1.2/1.3. `server_name` lists both names, which already covers the tunnel's `Host: chat.example.com`.

**Changes made:**

| # | File | Change | Why |
|---|---|---|---|
| E1 | `configs/nginx-chat.conf` | `listen 80` -> `listen 80 default_server`; `listen 443 ssl http2` -> `listen 443 ssl http2 default_server`; comment added: remove Ubuntu's `/etc/nginx/sites-enabled/default` | On .44 the public Host was only served because chat was the sole vhost (accidental default). A fresh Ubuntu nginx ships `sites-enabled/default` as `default_server` on :80. Explicit default makes any Host (or a VIP-IP probe) land on chat, and an explicit duplicate makes `nginx -t` fail loudly instead of quietly serving the Ubuntu welcome page. |
| E2 | `configs/nginx-chat.conf` | Cert requirements comment added above `ssl_certificate` (no path change) | cloudflared verifies the origin: `caPool` = int-EXAMPLE-CA root only, `originServerName` = chat.int. The cert must be issued by int-EXAMPLE-CA with SAN `chat.int.example.internal`, and be identical on both nodes. Otherwise chat.example.com returns 502 right after cutover. |
| E3 | `configs/nginx-chat.conf` (ufw header) | Added explicit `allow from 10.1.0.84` and `.85` to port 443 (tunnel1/tunnel2); relabelled the /16 rule "open-webui internal" | The /16 rule already covered them (condition 4 met), but public traffic depends ONLY on these two sources. Named rules stop a later /16 tightening from silently cutting the public site. |
| E4 | `configs/haproxy.cfg` | `balance source` + `hash-type consistent` -> `balance roundrobin` (comment explains) | HAProxy binds 127.0.0.1:8081 and its only client is local nginx, so the source is always 127.0.0.1. `balance source` sent every non-cookie request on a node to ONE backend. §3.2's "routed by their internal source IP" is not what happens. Cookie stickiness still pins browsers; API/MCP calls are stateless with shared PG/Redis. **§3.2 fallback bullet is superseded by this.** |
| E5 | `configs/haproxy.cfg` | `cookie OWUISRV ... httponly` -> `... httponly secure` | Browsers only reach chat over HTTPS (Cloudflare edge or nginx :443; :80 redirects), so the stickiness cookie should not be sendable over plain HTTP. |

**Not changed. Open items for Henry/coordinator:**

- O1 (blocks the haproxy design): haproxy targets `OWUI_A_IP:8080` / `OWUI_B_IP:8080`, but on .44 Open WebUI binds **127.0.0.1:8080 only** (`HOST`/`PORT` env). The new app must bind the node IP (or 0.0.0.0, ufw-limited to the two node IPs as drafted). The keepalived check `curl 127.0.0.1:8080/health` also needs a loopback listener. 0.0.0.0 covers both. `configs/compose/owui-app/` is empty, so I could not check this.
- O2: nginx `upstream owui_haproxy { keepalive 32; }` is ineffective while `location /` always sends `Connection "upgrade"`. It's harmless (parity with live) but not a real keepalive pool. A `map $http_upgrade $connection_upgrade` would fix it if wanted.
- O3: `X-Forwarded-For $remote_addr` = parity with .44, so public users still appear as the tunnel IP (.84/.85), exactly as today. HAProxy's `option forwardfor except 127.0.0.0/8` adds nothing, because nginx connects from 127.0.0.1. No regression.
- O4: syntax not machine-checked here (no nginx/haproxy on this box). Run `nginx -t` and `haproxy -c -f` on owui-a/b at build time.
- Keepalived files: nothing edge-relevant to change. The tunnel hosts are on the same /24, so a VIP move only needs gratuitous ARP (keepalived default).

### Edge review (Kimi), update 2026-11-24: mirror of BOTH live vhosts

- E6: `configs/nginx-chat.conf` was **regenerated from the live .44 files** `chat` (sha256 `8342037d…`) and `chat-public` (`64ba77b7…`, OP1052,
  session labadmin-2d). It now has **two 443 server blocks with their own certs**, as live. The only intended deltas are `proxy_pass -> owui_haproxy`
  (4x), and `default_server` on the chat.int `:80` and `:443` (E1). Proven: undoing those two deltas gives back both live blocks byte-for-byte.
  Previous draft kept at `scratch/t1y/nginx-chat.conf.before-mirror`.
- E7: cert paths changed from the brief's single `/etc/ssl/owui/chat.{crt,key}` to the live paths
  `/etc/nginx/ssl/chat.int.example.internal.{crt,key}` (RequestId 198) and `/etc/nginx/ssl/chat.example.com.{crt,key}` (RequestId 238).
  One file can't serve two certs, because the chat.int cert's SAN does not include the public name. No build/compose file referenced `/etc/ssl/owui`.
  **Both certs are needed on both nodes.**
- E3 ufw comment now also names the LAN split-DNS reason (443 from LAN clients for `chat.example.com`).
- Cutover now needs the UDM record too: see `out/kimi-edge.md` section 10.
