# Brief: the front door — Cloudflare tunnel, DNS, Keycloak, cert (Kimi t1r)

Read 00-COMMON.md in this folder first and obey it.

Goal: know exactly what to change at cutover so chat.example.com and chat.int.example.internal point at the new VIP with no other change.

Find and report (read-only):
1. Cloudflare: which tunnel serves chat.example.com — tunnel name/id, whether it is remotely managed (dashboard/API config) or locally managed (config.yml), which host(s) run its cloudflared connector(s) (candidates: tunnel1/tunnel2, check the Codex Registry and memory), and the exact ingress rule (service URL, originRequest options like noTLSVerify/originServerName/httpHostHeader). Also any Cloudflare Access application or WAF rule on chat.example.com. Use the Cloudflare MCP / API read calls only. Cloudflare returns empty success for an under-scoped token: assert a known object exists before believing an absence.
2. Can the connector host(s) reach 10.1.0.x:443 on the DevNet VLAN (routing/firewall)? Check from the connector host with a TCP check to .202.44:443 only.
3. Internal DNS: the A record for chat.int.example.internal on DC1 (.202.5) — type, value, TTL, reverse record. Read-only (Get-DnsServerResourceRecord over WinRM/SSH as claude_admin).
4. Keycloak client openwebui-devnet (realm devnet): redirect URIs and web origins — confirm both hostnames are present and nothing is IP-bound. Read-only.
5. Current TLS cert on .44 nginx (/etc/nginx/sites-enabled/chat): issuer, SANs, expiry, path. Does chat.example.com traffic arrive at nginx with Host chat.example.com or chat.int? (read nginx server_name + the tunnel's httpHostHeader).

Write the cutover change list as exact steps (what to change, from -> to) and the rollback (to -> from).

Deliverable: C:\Users\labadmin\Scripts\owui-ha\out\kimi-edge.md
