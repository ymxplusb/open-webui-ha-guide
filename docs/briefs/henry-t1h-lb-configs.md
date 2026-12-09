# Brief: draft the load-balancer configs (Henry t1h)

Read 00-COMMON.md in this folder first and obey it.

Draft (files only, nothing deployed) for owui-a and owui-b, which each run: keepalived (VRRP, one VIP), nginx (TLS termination for chat.int.example.internal AND chat.example.com, same behaviour as today's vhost), haproxy (balances to the Open WebUI container on BOTH VMs, port 8080).

Start by reading today's vhost read-only: `ssh -n -i ~/.ssh/claude_admin claude_admin@10.1.0.44 'sudo -n cat /etc/nginx/sites-available/chat'` and keep every header/limit/timeout/websocket/HSTS setting (websockets, 900 s timeouts, /oauth/oidc/login location).

Chain: client -> VIP:443 nginx (TLS) -> haproxy 127.0.0.1:8081 -> owui-a:8080 / owui-b:8080. (Or tell me if nginx upstream alone is simpler and equally good — argue it.)

Write to C:\Users\labadmin\Scripts\owui-ha\configs\ :
- keepalived-owui-a.conf, keepalived-owui-b.conf (VRRP unicast peers, priority 150/100, auth via a placeholder token name, track script that checks local nginx AND local Open WebUI /health; nopreempt considerations)
- haproxy.cfg (health check GET /health, websocket-safe timeouts `timeout tunnel 1h`, `balance source` or cookie stickiness — justify, stats on localhost only)
- nginx-chat.conf (both server_names, cert paths /etc/ssl/owui/chat.crt|key, ufw-equivalent allow list as a comment)
- sysctl note (net.ipv4.ip_nonlocal_bind=1)
Placeholders: OWUI_A_IP, OWUI_B_IP, VIP, VRRP_PASS_ENV.

Deliverable summary: C:\Users\labadmin\Scripts\owui-ha\out\henry-lb.md
