# DL-15: publish lake.example.com (ClickHouse on chdl-1), OP #1065

Run 2026-11-24 ~07:00-07:25 UTC by agent `agent-lakepub` (coordinator labadmin-7e), from the workstation admin-ws (.50.198).
Authority: James, 2026-11-24, OP #1065: "work like the other apps". Precedent copied: chat.example.com.
No secret values appear here. Credentials are named by Vault path only.

## Status

| # | Step | Result |
|---|---|---|
| 1 | UDM static DNS `lake.example.com` A 10.1.0.170 | **DONE**, read back |
| 2 | chdl-1 ufw 8443/tcp from tunnel1 .84 and tunnel2 .85 | **DONE**, read back; both tunnels reach `/ping` with TLS verified |
| 3a | Tunnel <CF_TUNNEL_ID> ingress rule for lake | **BLOCKED**: no credential we hold has Tunnel Write (401 `Not authorized`, code 1001). Config is still **v51, 34 rules, unchanged** |
| 3b | Proxied CNAME `lake` -> `<CF_TUNNEL_ID>-….cfargotunnel.com` | **NOT CREATED, on purpose**. See "Why the CNAME was held back" below |
| 4 | Access app for lake.example.com | **DONE**, id `3f6f60a1-9d57-4cc7-87a3-bcb793f8f40f`, read back |
| 5a | LAN proof (UDM path) | **PASS**: `/ping` 200, `Ok.`, TLS verified against int-EXAMPLE-CA |
| 5b | Edge proof | **Pending step 3**. Edge returns 530 / error 1016 (no public DNS for lake yet). The workstation egresses as **216.82.9.170, a bypassed WAN IP**, so it cannot show the Access login. The policy set was proven by reading it back instead |

**To finish (James):** either mint a token with Tunnel Write and run section 3 with it, or add the route in the dashboard (section 3, option B). Then run section 6.

---

## 0. Pre-checks (read-only)

```bash
ssh -n -i ~/.ssh/claude_admin claude_admin@10.1.0.170 'sudo -n ufw status numbered; sudo -n ss -ltnp | grep :8443;
  echo | openssl s_client -connect 127.0.0.1:8443 -servername lake.int.example.internal 2>/dev/null |
  openssl x509 -noout -subject -issuer -enddate -ext subjectAltName'
curl -s https://api.ipify.org                 # workstation egress IP
nslookup lake.int.example.internal 10.1.0.5
```
Evidence:
- chdl-1 is Ubuntu 24.04.5. ClickHouse listens on `127.0.0.1:8443` and `10.1.0.170:8443`.
- Cert: subject `CN=chdl-1.int.example.internal`, issuer `int-EXAMPLE-CA`, notAfter **2027-11-24 06:54:30 GMT**, SAN `chdl-1.int.example.internal, lake.int.example.internal, lake.example.com`.
- DC1: `lake.int.example.internal` A 10.1.0.170.
- Workstation egress: **216.82.9.170** (one of James's two bypass IPs in policy 327e0121).

Cloudflare control object (the token is not under-scoped; asserted before every read/write):
`GET /accounts/<CF_ID_1>/cfd_tunnel/<CF_TUNNEL_ID>` -> 200, `example-tunnel`, connections from origin_ip 216.82.9.170, cloudflared 2026.11.0.

## 1. UniFi static DNS (UDM-SE)

Tool: `C:/Users/labadmin/.claude/tools/example-tools/udm_api.py`. It uses the Vault key `creds/network/unifi` field `local_api_key` and the UDM cert pin `862c32d5`.
Precedent read first: record `<CF_DNS_RECORD_ID>` = `{"key":"chat.example.com","record_type":"A","ttl":0,"value":"10.1.0.169","enabled":true,"port":0,"priority":0,"weight":0}`.

```bash
PY=C:/Users/labadmin/AppData/Local/Programs/Python/Python313/python.exe; U=C:/Users/labadmin/.claude/tools/example-tools/udm_api.py; export MSYS_NO_PATHCONV=1
$PY -I $U GET  /proxy/network/v2/api/site/default/static-dns          # before: 38 records
$PY -I $U POST /proxy/network/v2/api/site/default/static-dns \
  '{"enabled":true,"key":"lake.example.com","port":0,"priority":0,"record_type":"A","ttl":0,"value":"10.1.0.170","weight":0}'
$PY -I $U GET  /proxy/network/v2/api/site/default/static-dns          # after: 39 records
```
Read-back:
- POST -> 200, `{"_id":"9aa6a0e7-22a8-40f2-bab7-aca68e331578","enabled":true,"key":"lake.example.com","record_type":"A","ttl":0,"value":"10.1.0.170",...}`
- before/after diff: 38 -> 39 records, **0 existing records changed**, 1 new (the one above).
- Answers: `nslookup -type=A lake.example.com` against 10.1.0.1, 10.1.2.1 and DC2 10.1.0.16 all return **10.1.0.170**.
- DC1 (10.1.0.5) first gave NXDOMAIN. It had cached a negative answer from a query sent a few seconds after the POST, before the UDM reloaded. Fixed with the same cache clear the chat cutover used:
  `ssh -n -i ~/.ssh/claude_admin claude_admin@10.1.0.5 'powershell -NoProfile -Command "Clear-DnsServerCache -Force; (Resolve-DnsName lake.example.com -Server 10.1.0.5 -DnsOnly -NoHostsFile -Type A).IPAddress"'` -> `10.1.0.170`.
  Lesson for the guide: query the DCs only after the UDM answers.

Rollback: `DELETE /proxy/network/v2/api/site/default/static-dns/9aa6a0e7-22a8-40f2-bab7-aca68e331578`.

## 2. chdl-1 firewall

```bash
ssh -n -i ~/.ssh/claude_admin claude_admin@10.1.0.170 '
  sudo -n ufw status numbered > /tmp/lakepub-ufw-before.txt
  for ip in 10.1.0.84 10.1.0.85; do
    sudo -n ufw allow from $ip to any port 8443 proto tcp comment "cloudflared -> lake (#1065)"; done
  sudo -n ufw status numbered > /tmp/lakepub-ufw-after.txt
  diff /tmp/lakepub-ufw-before.txt /tmp/lakepub-ufw-after.txt; rm -f /tmp/lakepub-ufw-*.txt'
```
Read-back diff (rules 1-9 unchanged; only the v6 SSH rule renumbered 10 -> 12):
```
> [10] 8443/tcp                   ALLOW IN    10.1.0.84             # cloudflared -> lake (#1065)
> [11] 8443/tcp                   ALLOW IN    10.1.0.85             # cloudflared -> lake (#1065)
```
Reach from both connectors, using the tunnel's own caPool:
```bash
for h in 84 85; do ssh -n -i ~/.ssh/claude_admin claude_admin@10.1.0.$h '
  getent hosts lake.int.example.internal
  curl -sS -o /dev/null -w "code=%{http_code} verify=%{ssl_verify_result}\n" --cacert /etc/cloudflared/wazuh-origin-ca.crt https://lake.int.example.internal:8443/ping'; done
```
Both: `10.1.0.170 lake.int.example.internal`, `code=200 verify=0`, body `Ok.`

Rollback: `sudo ufw delete allow from 10.1.0.84 to any port 8443 proto tcp` (repeat for .85).

## 3. Cloudflare tunnel route + CNAME (BLOCKED, ready to run)

### What was tried
- Read: `GET /accounts/<acc>/cfd_tunnel/<CF_TUNNEL_ID>/configurations` -> **version 51, 34 rules**, source `cloudflare`, plus a `warp-routing` key. Chat rule (index 16):
  `{"service":"https://chat.int.example.internal","hostname":"chat.example.com","originRequest":{"caPool":"/etc/cloudflared/wazuh-origin-ca.crt","originServerName":"chat.int.example.internal"}}`. The catch-all (index 33) is `{"service":"http_status:404","originRequest":{}}`.
- `PUT …/configurations` with the full config plus one new rule:
  - Vault token (`creds/cloudflare` field `Token`) -> **401 `{"code":1001,"message":"Not authorized"}`**
  - Cloudflare MCP (James's OAuth session) -> **401**, needs `argotunnel.write`, `teams-connectors.write` or `teams-connector-cloudflared.write`
  - `creds/apps/cloudflare/mcp-openwebui`: its Vault note says it is read-only, so it was not tried.
  - `creds/cloudflare` `global_api_key` needs the account email; `GET /accounts/<acc>/members` returns 403 with the token, so it could not be used. No emails were guessed.
- Re-read afterwards: still **v51, 34 rules**, every rule identical (compared in code). **Nothing changed.**

### Why the CNAME was held back
Option B below (the dashboard route) creates the CNAME itself. A CNAME created by hand first can make the dashboard refuse the route ("record already exists"). With option A, the same script creates it. Until then, lake has no public DNS, so the edge answers 530/1016. Nothing is exposed.

### Option A: API, after James mints a token
James creates an API token with **Account > Cloudflare Tunnel: Edit** and **Zone example.com > DNS: Edit**. He stores it in Vault, e.g. `creds/cloudflare` field `TunnelToken` (agents never see the value). Then:

```js
// exact rule to insert, immediately before the catch-all; every other rule unchanged
{"service":"https://lake.int.example.internal:8443","hostname":"lake.example.com",
 "originRequest":{"caPool":"/etc/cloudflared/wazuh-origin-ca.crt","originServerName":"lake.int.example.internal"}}
```
```
GET  /accounts/<CF_ID_1>/cfd_tunnel/<CF_TUNNEL_ID>/configurations   -> assert version 51 (or re-diff), no lake rule, last = http_status:404
PUT  same path, body {"config": {<all existing keys incl. warp-routing>, "ingress": [<rules 0-32 verbatim>, <lake rule>, <catch-all>]}}
     Authorization: Bearer <TunnelToken>
GET  same path -> version 52, 35 rules, rules != lake byte-identical (sorted-key JSON) and in order, lake at index 33, catch-all last
POST /zones/<CF_ID_3>/dns_records
     {"type":"CNAME","name":"lake","content":"<CF_TUNNEL_ID>.cfargotunnel.com","proxied":true,"ttl":1,
      "comment":"OP #1065 data lake (ClickHouse chdl-1)"}
GET  /zones/<CF_ID_3>/dns_records?name=lake.example.com   -> 1 CNAME, proxied true
```
The PUT body is built from the GET just before it, so nothing else is retyped. The same in-code diff this run used is the acceptance test.

### Option B: dashboard (no token)
Zero Trust > Networks > Tunnels > `example-tunnel` > Published application routes > Add:
subdomain `lake`, domain `example.com`, path empty, service **HTTPS** `lake.int.example.internal:8443`;
Additional application settings > TLS: **Origin Server Name** `lake.int.example.internal`, **CA Pool** `/etc/cloudflared/wazuh-origin-ca.crt`; leave No TLS Verify **off**.
This creates the proxied CNAME. Then read back the API config (v52, 35 rules) and diff it against v51.

Either way, confirm on both connectors: `journalctl -u cloudflared --since -10min | grep "Updated to new configuration"` shows `version=52` with the lake rule.

## 4. Cloudflare Access application

Chat's app read first: `GET /accounts/<acc>/access/apps/dfa9d12c-e918-4d22-88f5-d0b0c7ed0532` (Open WebUI). It has `allowed_idps` = OTP `00b0e688…` + Entra `b8bbcc6e…`, session 24h, and these policies:

| Prec | Id | Name | Decision | Rule |
|---|---|---|---|---|
| 1 | 327e0121 | Bypass - James WAN IPs (reusable, OP1030) | bypass | ip 216.82.9.170/32, 73.229.123.99/32 |
| 2 | fe101ac5 | Entra ID | allow | login_method Entra |
| 3 | 1475d7e0 | Personal Email | allow | login_method OTP + require James's personal email |
| 4 | df7d28aa | BRX email | allow | login_method OTP + require James's BRX email |
| 5 | d43da14c | Gov Email | allow | login_method OTP + require James's .mil email |
| 6 | 0397d9a9 | MMC Government Email | allow | three other people, OTP |

Identity providers: `00b0e688-5471-46bf-a6f9-9f5a0df496f1` = **onetimepin**, `b8bbcc6e…` = azureAD.
The ruling is "OTP, restricted to James". So lake gets **only the OTP idp**, the bypass, and James's three OTP policies. Entra and MMC are left out. All are the existing reusable policies, attached by id; none was modified.

```
POST /accounts/<CF_ID_1>/access/apps     (Bearer <creds/cloudflare Token>)
{"type":"self_hosted","name":"Data Lake (ClickHouse)","domain":"lake.example.com",
 "self_hosted_domains":["lake.example.com"],"destinations":[{"type":"public","uri":"lake.example.com"}],
 "logo_url":"https://api.iconify.design/simple-icons/clickhouse.svg?width=128&height=128","app_launcher_visible":true,
 "allowed_idps":["00b0e688-5471-46bf-a6f9-9f5a0df496f1"],"auto_redirect_to_identity":false,"session_duration":"24h",
 "enable_binding_cookie":false,"http_only_cookie_attribute":true,"options_preflight_bypass":false,
 "policies":[{"id":"327e0121-8f4a-432b-8204-12a545f19552","precedence":1},
             {"id":"1475d7e0-3f91-430b-8ef4-e13716432ca6","precedence":2},
             {"id":"df7d28aa-d242-420f-9630-06e6ea40caa6","precedence":3},
             {"id":"d43da14c-430c-4fe8-859b-70ff032f6a66","precedence":4}]}
```
(The Cloudflare MCP OAuth session got 403 `auth.forbidden` on this POST. The Vault token succeeded.)

Read-back, `GET /accounts/<acc>/access/apps/3f6f60a1-9d57-4cc7-87a3-bcb793f8f40f` -> 200:
- `Data Lake (ClickHouse)`, domain `lake.example.com`, `allowed_idps ["00b0e688…"]` (OTP only), session 24h, aud `3aa529d0…`
- policies: 1 `327e0121` bypass (the 2 WAN IPs) · 2 `1475d7e0` Personal Email (OTP + James's email) · 3 `df7d28aa` BRX email (OTP + James's email) · 4 `d43da14c` Gov Email (OTP + James's email)
- The reused policies' `updated_at` did not change (2026-11-21 / 2026-02-19), so none was modified.
- Chat's app is unchanged: `updated_at 2026-11-21T23:02:55Z`, same 6 policies.

Rollback: `DELETE /accounts/<acc>/access/apps/3f6f60a1-9d57-4cc7-87a3-bcb793f8f40f`. Do not delete the reusable policies.

## 5. Proofs

### 5a. LAN path (UDM DNS) [PASS]
The workstation resolver is 10.1.2.1 (UDM), per `ipconfig /all`.
```bash
nslookup -type=A lake.example.com          # Server unifi.localdomain 10.1.2.1 -> 10.1.0.170
curl -sS -w "\nhttp=%{http_code} ssl_verify=%{ssl_verify_result} ip=%{remote_ip}\n" \
  --cacert ~/.config/codex-vault/int-EXAMPLE-CA.crt https://lake.example.com:8443/ping
#   Ok.   http=200 ssl_verify=0 ip=10.1.0.170
curl -sS -o /dev/null -w "%{http_code}\n" https://lake.example.com:8443/ping      # Windows store: 200
openssl s_client -connect lake.example.com:8443 -servername lake.example.com -CAfile <int-EXAMPLE-CA>
#   issuer int-EXAMPLE-CA, Verify return code: 0 (ok)
```

### 5b. Edge path [PENDING step 3]
```bash
curl -s -o /dev/null -A lakepub-1065/1.0 -w "%{http_code}\n" --resolve lake.example.com:443:104.21.60.71 https://lake.example.com/ping   # 530, error code: 1016
curl -s -o /dev/null -A lakepub-1065/1.0 -w "%{http_code}\n" --resolve chat.example.com:443:104.21.60.71 https://chat.example.com/ping   # control: 200
curl -s -H 'accept: application/dns-json' 'https://cloudflare-dns.com/dns-query?name=lake.example.com&type=A'   # Status 3 (NXDOMAIN), expected until step 3
```
This workstation egresses as **216.82.9.170, a bypassed IP**. From here a request will skip Access (the bypass works as designed) and cannot show the OTP login. The non-bypass behaviour is proven by the policy read-back in section 4.

## 6. After step 3 (to run, with evidence)
1. `curl -s -H 'accept: application/dns-json' 'https://cloudflare-dns.com/dns-query?name=lake.example.com&type=A'` -> Cloudflare anycast IPs.
2. From the workstation (bypass IP): `curl -sS -A lakepub-1065/1.0 --resolve lake.example.com:443:<edge-ip> https://lake.example.com/ping` -> **200 `Ok.`** from ClickHouse through the tunnel. The public port is 443; cloudflared reaches :8443 on the origin.
3. From a non-bypass egress (phone on cellular, or any host whose `curl api.ipify.org` is not one of the two WAN IPs): the same URL -> **302** to `https://<team>.cloudflareaccess.com/cdn-cgi/access/login/lake.example.com…`. In a browser: the one-time PIN email prompt, accepted only for James's three addresses.
4. On a LAN host: `getent hosts lake.example.com` -> 10.1.0.170 (the UDM record wins, so LAN traffic never goes through Cloudflare).

## 7. Notes / open items
- **LAN reach is limited by ufw.** chdl-1 8443 accepts only .202.105-107 (NiFi), .80 (Grafana), .44 (ollama-1), .50.198 (this workstation), 10.9.0.0/24 (VPN) and now .84/.85. Other LAN clients that resolve lake.example.com to .170 will time out. "LAN users resolve it directly" works today only from those sources. Widening it (e.g. 10.1.5.0/16 like chat) needs a ruling; it was not changed here.
- The UDM record is A-only. IPv6-preferring LAN clients would get Cloudflare's AAAA once the CNAME exists and go through the tunnel and Access. That still works; it is the same note as chat (p5-cutover §4).
- Neither the Vault token nor the Cloudflare MCP session has Tunnel Write. Every future tunnel route needs the dashboard or a new token.
- Scratch dir `scratch/agent-lakepub/` removed. Nothing left on remote hosts (the ufw temp files were deleted in the same command).

## Completion by coordinator (2026-11-24)
- James supplied/approved his Cloudflare login email for the global API key (Vault creds/cloudflare global_api_key; email now stored as field global_api_email, CAS write).
- Tunnel <CF_TUNNEL_ID> config v51 -> v52: ONE rule added before the catch-all: {"hostname":"lake.example.com","service":"https://lake.int.example.internal:8443","originRequest":{"caPool":"/etc/cloudflared/wazuh-origin-ca.crt","originServerName":"lake.int.example.internal"}}; all 33 existing rules byte-identical (asserted); readback == intended.
- DNS: proxied CNAME lake -> <CF_TUNNEL_ID>.cfargotunnel.com (comment "OP #1065 data lake"), read back.
- Proof from a bypassed WAN IP (216.82.9.170) via edge 172.67.193.100: lake /ping 200 "Ok."; chat /api/version 200 and graph /api/health 200 (no regression). OTP login prompt from a non-bypassed network still to be checked by James (phone on cellular).
- API method: GET/PUT accounts/<acc>/cfd_tunnel/<tunnel>/configurations with X-Auth-Email + X-Auth-Key; POST zones/<zone>/dns_records.
