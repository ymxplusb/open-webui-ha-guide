# Sections 50-59: the MCP VM (ollama-1) as a by-hand build. OP #1074, seat s41 (coordinator labadmin-7e).
# Exec'd by gen3.py (integrator wires it). Evidence: read-only inspection of ollama-1 .202.44, kali-1 .202.23 and
# WinDesk3 .202.17 on 2026-11-24 (systemctl cat, docker inspect, ufw, dpkg, venv freeze, sha256), plus
# out/henry-sidecars.md, out/mon-02-coverage.md, out/mon-03-tune.md, out/dl-11-chdl1.md and memory notes.
# nv=False only where the inspection proved the file/state exists exactly as written. No secret values anywhere.

# ------------------------------------------------------------------ 50
section('s50', '50', 'The MCP VM (lab: ollama-1): MCP inventory, what runs there and how it is reached',
        'Open WebUI itself left this host at the cutover, but almost everything it calls still lives here: Ollama on the two L4 GPUs, nine tool servers, two terminals and the Systems Admin broker. Section 8 already covers the TLS ingress (<code>:8443</code>, <code>owui-sidecars</code>) and the SSH relay for the broker; section 32 covers mcp-clickhouse. <b>Sections 50-59 are the missing part: how each service on this host was installed</b>, so the host can be rebuilt from an empty Ubuntu VM. Rebuild order: 51 (OS, driver, Docker, users, firewall) &rarr; 52 (Ollama) &rarr; 53-58 (one service each, any order) &rarr; 59 (broker) &rarr; section 8 (ingress + relay) &rarr; 32 (clickhouse) &rarr; 12.1/12.3 (prove from both app nodes).')
w('<h3 class="sub">The MCP VM: what it is at a new site (OP #1080)</h3>')
p('At a new site, parts 8 and 50-59 build one dedicated <b>MCP VM</b> (MCP_VM / MCP_VM_IP in the variables table of 0; SIDECAR_IP is the same address) next to the two app nodes and the DB VM. '
  'It carries every MCP / tool server, the two terminals, the Systems Admin broker and the TLS sidecar ingress that publishes them to the app nodes. '
  '<b>In the lab the MCP VM is ollama-1</b> (10.1.0.44), which is also the GPU box that runs Ollama on two L4 cards, so the lab commands name ollama-1 throughout: read "the MCP VM" for it. '
  'Kali Linux (57) stays its own VM because the MCP VM only bridges to it over SSH.')
table(['Piece', 'Must sit with the GPU?', 'Where it goes at a new site', 'Section'], [
    ['NVIDIA driver, GPU passthrough (51.1-51.2)', '<b>yes</b>', 'the GPU box only; a CPU-only MCP VM skips 51.1-51.2', '51'],
    ['Ollama + <code>ollama-preload</code> + <code>ollama-idle-unload</code>', '<b>yes</b> (models load into GPU memory)', 'the GPU box (OLLAMA_GPU_HOST). Same VM as the MCP VM only if that VM has the GPU', '52.1-52.4'],
    ['<code>gb10-ai-exporter</code> (GPU and Ollama metrics, :9835)', '<b>yes</b> (reads <code>nvidia-smi</code> and the local Ollama)', 'the GPU box; point the Prometheus job (61) at it', '52.5'],
    ['Burp bridge + tunnel, Ghidra, JADX, Wazuh bridge, Veeam MCP, Kali bridge, mcp-clickhouse', 'no (pure MCP, CPU only)', 'the MCP VM', '53-56, 32'],
    ['Coding and Antigravity terminals + egress proxy', 'no', 'the MCP VM (Docker, no GPU runtime: <code>nvidia-container-toolkit</code> is not installed, 51.2)', '58'],
    ['Systems Admin broker + private sshd + relay', 'no', 'the MCP VM', '59, 8.3'],
    ['Sidecar ingress nginx <code>:8443</code>', 'no', 'the MCP VM. <code>/ollama/</code> points at 127.0.0.1:11434 only when Ollama is on the same VM; otherwise at <code>OLLAMA_GPU_IP:11434</code> (8 intro), or drop <code>/ollama/</code> and list the GPU box directly in OLLAMA_BASE_URLS', '8.1'],
    ['node_exporter, ufw, service accounts, Docker', 'no', 'both boxes need node_exporter and ufw; Docker and the service accounts only on the MCP VM', '51.3-51.6'],
])
p('<b>If Ollama is on a different box:</b> its ufw must allow 11434 from MCP_VM_IP (when proxied through <code>/ollama/</code>) or from both app node IPs (when listed directly); 51.5 then splits: '
  'the 9835 rules go to the GPU box, the 8443 rules stay on the MCP VM. Monitoring (61) scrapes node_exporter on both and the GPU exporter on the GPU box.')
w('<h3 class="sub" id="mcp-inventory">MCP inventory: every tool server Open WebUI is configured with (audited 2026-11-24, OP #1080)</h3>')
p('Source: the live <code>tool_server.connections</code> (19) and <code>terminal_server.connections</code> (2) rows of the <code>config</code> table on owui-db (names, types and URLs only), '
  'every listener and unit on ollama-1 and kali-1, and the MCP units on the monitoring host (.202.80) and SonarQube host (.202.76), all read-only. '
  'The two Functions (47.1) are filters that make no outbound call; of the two Tools (47.2) only Systems Admin (SSH) calls out (through the broker socket). '
  '<b>#</b> = the connection index in 46.1. <b>Auth</b> names the Vault path; no value appears in this guide.')
table(['Name (#)', 'Runs on', 'Unit / container', 'Local port', 'Ingress path', 'Install section', 'Open WebUI config', 'Auth (Vault path)'], [
    ['<b>On the MCP VM</b>', '', '', '', '', '', '', ''],
    ['Burp Suite (7, OpenAPI)', 'MCP VM; Burp Pro itself on BURP_HOST (WinDesk3)', '<code>burp-mcp-bridge.service</code> (mcpo) + <code>burp-mcp-tunnel.service</code> (ssh -L to Burp :9876)', '127.0.0.1:8790 (tunnel 127.0.0.1:9876)', '<code>/burp/</code>', '53', '46.1', '<code>creds/apps/burp-mcp</code> #api_key, #tunnel_ssh_private_key'],
    ['Wazuh (12, OpenAPI)', 'MCP VM', '<code>openwebui-wazuh-bridge.service</code>', '127.0.0.1:8765', '<code>/wazuh/</code>', '55.1', '46.1', '<code>creds/apps/wazuh/openwebui-readonly</code> #bridge_token'],
    ['Ghidra (13, MCP)', 'MCP VM', '<code>ghidra-headless-mcp.service</code>', '127.0.0.1:1351', '<code>/ghidra/mcp</code>', '54', '46.1', '<code>creds/apps/claude-code/mcp/ghidra</code> #headers_json'],
    ['JADX (14, MCP)', 'MCP VM', '<code>jadx-headless-mcp.service</code>', '127.0.0.1:8650', '<code>/jadx/mcp</code> (bearer checked by nginx)', '54', '46.1', '<code>creds/apps/openwebui/sidecars</code> #jadx_bearer'],
    ['Veeam Bunker (16, MCP)', 'MCP VM', '<code>veeam-vbr-mcp.service</code> -&gt; container <code>veeam-vbr-mcp</code>', '127.0.0.1:8794', '<code>/veeam/mcp</code>', '55', '46.1', '<code>creds/platform/veeam/bunker-mcp</code> #mcp_bearer (#username #password for VBR)'],
    ['Kali Linux (17, OpenAPI)', 'MCP VM (bridge) -&gt; kali-1', '<code>kali-mcp-bridge.service</code> (mcpo, stdio over SSH to kali-1)', '127.0.0.1:8791', '<code>/kali/</code>', '56', '46.1', '<code>creds/apps/claude-code/mcp/kali</code> #headers_json; SSH key <code>creds/apps/openwebui/toolhost/kali-bridge-ssh</code>'],
    ['ClickHouse Lake (18, MCP)', 'MCP VM', '<code>mcp-clickhouse.service</code> -&gt; container <code>mcp-clickhouse</code>', '127.0.0.1:8000', '<code>/clickhouse/mcp</code>', '32', '46.1, 32', '<code>creds/apps/clickhouse/chdl-1</code> #mcp_auth_token, #mcp_ro'],
    ['Coding Workspace (terminal)', 'MCP VM', '<code>openwebui-coding-terminal.service</code> + <code>-proxy.socket</code>', '127.0.0.1:8128', '<code>/term/coding/</code>', '58', '46.3', '<code>creds/apps/openwebui/toolhost/coding-terminal</code> #api_key'],
    ['Antigravity Workspace (terminal)', 'MCP VM', '<code>openwebui-antigravity.service</code> + <code>-proxy.socket</code> + <code>-egress.socket</code>', '127.0.0.1:8129', '<code>/term/antigravity/</code>', '58', '46.3', '<code>creds/apps/openwebui/toolhost/antigravity-terminal</code> #api_key, #keyring_passphrase'],
    ['Systems Admin (SSH) (Workspace Tool)', 'MCP VM', '<code>openwebui-ops-broker.socket/.service</code> + <code>openwebui-ops-sshd.service</code>', 'unix socket; 127.0.0.1:22270', 'SSH relay (8.3 / 9.9), not nginx', '59, 8.3, 9.9', '47.2', '<code>creds/apps/openwebui/toolhost/ops-broker-*</code> #private_key'],
    ['Ollama (model server, not MCP)', 'GPU box (lab: the MCP VM)', '<code>ollama.service</code>', '*:11434', '<code>/ollama/</code>', '52', '43', 'none (allowlists)'],
    ['<b>On kali-1 (behind the Kali bridge)</b>', '', '', '', '', '', '', ''],
    ['kali-server-mcp (API) + mcp-server (stdio)', 'kali-1 (KALI_IP)', '<code>kali-server-mcp.service</code>; <code>mcp-server</code> started per SSH session as user <code>mcp</code> (forced command; <code>mcp-server.service</code> stays disabled)', '127.0.0.1:5000', 'none (SSH 22, <code>from=</code> per key)', '57', 'via #17', 'SSH keys only (57.2); kali account <code>creds/infra-accounts/local/kali-1-kali</code>'],
    ['<b>Platform MCP servers on their own hosts (not on the MCP VM)</b>', '', '', '', '', '', '', ''],
    ['Grafana (4, MCP)', 'monitoring host (lab .202.80)', '<code>mcp-grafana-rw.service</code> (read-only sibling <code>mcp-grafana.service</code> on :8000 = <code>/mcp</code>)', '172.18.0.1:8001', '<code>https://graph.int…/mcp-rw</code> (nginx container)', '<b>50.1</b>', '46.1', 'key <code>creds/apps/mcp-gateway/grafana-rw</code> #mcp_bearer; header X-Grafana-Service-Account-Token <code>creds/apps/openwebui/user-labadmin/grafana</code> #token'],
    ['SonarQube (1, MCP)', 'SonarQube host (lab .202.76)', '<code>sonarqube-mcp-rw.service</code> (read-only sibling <code>sonarqube-mcp.service</code> :8095 = <code>/mcp</code>)', '127.0.0.1:8096', '<code>https://sonar.int…/mcp-rw</code>', '<b>50.2</b>', '46.1', 'caller\'s SonarQube user token <code>creds/apps/openwebui/user-labadmin/sonarqube</code> #token (the server holds none)'],
    ['GitLab (0, MCP)', 'GitLab (lab .202.81)', 'built into GitLab (<code>/api/v4/mcp</code>)', '-', 'GitLab URL', 'vendor feature (not in this guide)', '46.1', '<code>creds/apps/openwebui/user-labadmin/gitlab</code> #token'],
    ['Graylog (2, MCP)', 'Graylog (lab .202.12)', 'built into Graylog (<code>/api/mcp</code>)', '-', 'Graylog URL', 'vendor feature', '46.1', 'auth None + header Authorization <code>creds/apps/claude-code/mcp/graylog</code> #headers_json'],
    ['OpenProject (3, MCP)', 'OpenProject host', 'built into OpenProject (<code>/mcp</code>)', '-', 'OpenProject URL', 'vendor feature', '46.1', '<code>creds/apps/openwebui/user-labadmin/openproject</code> #token'],
    ['Home Assistant (8, MCP)', 'Home Assistant (lab .50.202)', 'HA "Model Context Protocol Server" integration (<code>/api/mcp</code>)', '8123', 'HA URL (plain HTTP, open item in 19)', 'vendor feature', '46.1', '<code>creds/apps/homeassistant/openwebui</code> #token'],
    ['Cortex-1 (10) and Jarvis MCP (11)', 'CORTEX host cortex-1', 'part of the CORTEX application (<code>/mcp</code>, <code>/jarvis/mcp</code>)', '-', 'CORTEX URL', 'CORTEX installer (not in this guide)', '46.1', '<code>creds/apps/claude-code/mcp/cortex-1</code>; <code>creds/apps/cortex/cortex-1-chat-export</code> #jarvis_mcp_token'],
    ['Cloudflare Docs (5), Cloudflare API (6), Higgsfield (15), Bolt (9)', 'vendor cloud', '-', '-', 'vendor URL', 'none (SaaS)', '46.1, 46.2', 'none; <code>creds/apps/cloudflare/mcp-openwebui</code> #api_token; OAuth 2.1 per user; <code>creds/apps/claude-code/mcp/bolt</code> (Bolt fails upstream)'],
])
p('<b>At a new site</b> the MCP VM rows are rebuilt from this guide. The platform rows exist only if the site has that platform: GitLab, Graylog, OpenProject, Home Assistant and CORTEX bring their own MCP endpoint '
  '(enable it in that product, then add the connection in 46.1 with the site URL and a token of the site), the SaaS rows need only outbound HTTPS and a key, and Grafana and SonarQube need the small MCP units in 50.1 and 50.2. '
  'Every remote endpoint must allow <b>both</b> app node IPs (12.3).')
w('<h3 class="sub">Lab MCP VM ollama-1: inventory (measured 2026-11-24)</h3>')
table(['Service', 'Unit / container', 'Runs as', 'Listens', 'Ingress path (8.1)', 'Version and pin', 'Secrets (Vault)'], [
    ['Ollama', '<code>ollama.service</code> + drop-in', 'ollama', '<code>*:11434</code>', '<code>/ollama/</code>', '0.40.16, install script pinned by <code>OLLAMA_VERSION</code>; never self-updates', 'none (no auth; allowlists)'],
    ['Burp bridge (mcpo)', '<code>burp-mcp-bridge.service</code>', 'burp-mcp', '127.0.0.1:8790', '<code>/burp/</code>', 'mcpo 0.0.20, <b>hash-locked</b> lock file', '<code>creds/apps/burp-mcp</code> #api_key, #tunnel_ssh_private_key'],
    ['Burp tunnel', '<code>burp-mcp-tunnel.service</code> (ssh -L)', 'burp-mcp', '127.0.0.1:9876', 'none (never exposed)', 'OpenSSH (Ubuntu)', 'same entry'],
    ['Ghidra MCP', '<code>ghidra-headless-mcp.service</code>', 'labadmin (AD)', '127.0.0.1:1351', '<code>/ghidra/</code>', 'Ghidra 12.2 (zip); ghidra-headless-mcp git <code>e3d71d68</code>; venv deps <b>not pinned</b> upstream (freeze in 54.2)', '<code>creds/apps/claude-code/mcp/ghidra</code> #headers_json (= GHMCP_API_KEY)'],
    ['JADX MCP', '<code>jadx-headless-mcp.service</code>', 'labadmin (AD)', '127.0.0.1:8650', '<code>/jadx/</code> (nginx bearer)', 'jadx-headless-mcp-v2 1.4.0 jar, sha256 <code>4ef9a3c0…</code> = GitHub release asset of <code>Samael-Z/jadx-headless-mcp</code> v1.4.0; saved copy <code>configs/ollama1/artifacts/jadx-headless-mcp/</code> (54.4)', '<code>creds/apps/openwebui/sidecars</code> #jadx_bearer (checked by nginx, 8.1)'],
    ['Wazuh bridge', '<code>openwebui-wazuh-bridge.service</code>', 'wazuh-bridge', '127.0.0.1:8765', '<code>/wazuh/</code>', 'our code, sha256 <code>2fd6c630…</code>', '<code>creds/apps/wazuh/openwebui-readonly</code> (see 55.1)'],
    ['Veeam VBR MCP', '<code>veeam-vbr-mcp.service</code> (oneshot: docker start/stop of container <code>veeam-vbr-mcp</code>, restart unless-stopped)', 'uid 10001', '127.0.0.1:8794', '<code>/veeam/</code>', 'veeam-mcp-server git <code>deac916</code>, uv.lock frozen; base image by tag', '<code>creds/platform/veeam/bunker-mcp</code> #username #password #mcp_bearer'],
    ['Kali bridge (mcpo)', '<code>kali-mcp-bridge.service</code>', 'kali-mcp-bridge', '127.0.0.1:8791', '<code>/kali/</code>', 'mcpo 0.0.20, same lock as Burp', '<code>creds/apps/claude-code/mcp/kali</code> #headers_json; ssh key <code>creds/apps/openwebui/toolhost/kali-bridge-ssh</code> #private_key, #public_key (56.1)'],
    ['mcp-clickhouse', '<code>mcp-clickhouse.service</code> (docker)', 'uid 65534', '127.0.0.1:8000', '<code>/clickhouse/</code>', 'v0.7.0 built from tag commit 80128445 (<b>section 32</b>)', '<code>creds/apps/clickhouse/chdl-1</code> #mcp_ro #mcp_auth_token'],
    ['Coding terminal', '<code>openwebui-coding-terminal.service</code> (docker) + proxy socket', 'uid 10001', '127.0.0.1:8128 (socket-activated)', '<code>/term/coding/</code>', 'open-terminal 0.17.21 pinned; base image by tag, apt unpinned', '<code>creds/apps/openwebui/toolhost/coding-terminal</code> #api_key'],
    ['Antigravity terminal', '<code>openwebui-antigravity.service</code> + proxy + egress', 'uid 10001; egress DynamicUser', '127.0.0.1:8129', '<code>/term/antigravity/</code>', 'agy CLI 1.5.14 by sha512 on top of the coding image', '<code>creds/apps/openwebui/toolhost/antigravity-terminal</code> #api_key, #keyring_passphrase; Google sign-in is manual'],
    ['Systems Admin broker', '<code>openwebui-ops-broker.socket/.service</code> + <code>openwebui-ops-sshd.service</code>', 'owui-ops-broker; sshd root', 'unix socket; 127.0.0.1:22270', 'SSH relay (8.3)', 'our code', '<code>creds/apps/openwebui/toolhost/ops-broker-{diagnostic,transfer,sonarqube-diagnostics,graylog-diagnostics}</code> #private_key, #public_key'],
    ['GPU / Ollama exporter', '<code>gb10-ai-exporter.service</code> + watchdog timer', 'root', '0.0.0.0:9835', 'none', 'our code, live sha256 <code>b663b39e…</code>', 'none'],
    ['node_exporter', '<code>prometheus-node-exporter.service</code>', 'prometheus', '*:9100', 'none', '1.7.0-1ubuntu0.3 (Ubuntu archive)', 'none'],
])
p('<b>Not on this host any more:</b> <code>open-webui.service</code> (disabled, kept for rollback), <code>open-webui-backup.timer</code> (disabled 2026-11-24, OP #1076; the last backup, <code>open-webui-20261124T093518Z.tar.zst.gpg</code>, was verified complete, and the 14 nightly files in <code>/var/backups/open-webui</code> stay as the rollback set until OP #1066 removes the old data dir, units and backups on 2026-12-01) and the <code>chat</code>/<code>chat-public</code> nginx vhosts (unlinked). Leave them out of a rebuild. Also present but unused by Open WebUI: snap <code>jadx-unofficial</code> 1.5.6 (the MCP uses its own jar) and the image <code>mcp/clickhouse:latest</code> (rejected in OP #1065).')
w('<h3 class="sub">How Open WebUI refers to each service (Admin &gt; Settings &gt; Tools / Terminals)</h3>')
table(['Connection', 'Type', 'URL (stored on owui-a/b)', 'Auth', 'Who sees it'], [
    ['Burp Suite', 'openapi', '<code>https://owui-sidecars.int.example.internal:8443/burp</code>', 'bearer = burp api_key', 'per tool-server grants (OP #536: shared entry for all users; <code>burp_james</code> James only)'],
    ['Wazuh', 'openapi', '<code>…:8443/wazuh</code>', 'bearer = bridge_token', 'per grants'],
    ['Ghidra', 'mcp', '<code>…:8443/ghidra/mcp</code>', 'bearer = GHMCP_API_KEY', 'per grants'],
    ['JADX', 'mcp', '<code>…:8443/jadx/mcp</code>', 'bearer = jadx_bearer (nginx)', 'per grants'],
    ['Veeam Bunker', 'mcp', '<code>…:8443/veeam/mcp</code>', 'bearer = one of MCP_TOKENS', 'administrators'],
    ['Kali Linux', 'openapi', '<code>…:8443/kali</code>', 'bearer = kali api_key', 'admin-only (<code>access_grants: []</code>)'],
    ['ClickHouse lake', 'mcp', '<code>…:8443/clickhouse/mcp</code>', 'bearer = mcp_auth_token', 'admin-only (section 32)'],
    ['Coding Workspace', 'terminal', '<code>…:8443/term/coding</code>', 'bearer = terminal api-key', 'per grants'],
    ['Antigravity Workspace', 'terminal', '<code>…:8443/term/antigravity</code>', 'bearer = antigravity api-key', 'per grants'],
    ['Systems Admin (SSH)', 'Tool (Workspace &gt; Tools)', 'unix socket via relay (8.3, 9.9)', 'none at protocol level; socket permissions', 'per tool grants'],
], cls='')
p('The URLs and keys above were rewritten from loopback values at the cutover (13.x, 14.x). The tables are from <code>out/henry-sidecars.md</code> (connection indices) and the 12.1 checks; a rebuild of this host changes none of them as long as the host name, the ingress paths and the keys stay the same. <b>If you rebuild with new keys, update each connection in Open WebUI</b> and the matching Vault field in the same change.')
step('50.1', 'Platform MCP server: Grafana (mcp-grafana, read-write instance used by Open WebUI)',
     'Open WebUI connection #4 (<code>https://graph.int.example.internal/mcp-rw</code>) is the Grafana project\'s own MCP server, run as a hardened systemd unit on the monitoring host and published by the nginx container that fronts Grafana. '
     'It can run on the MCP VM instead: then bind it to 127.0.0.1, add a <code>/grafana/</code> location to 8.1 and point connection #4 there. Files below are the live ones (read-only, 2026-11-24), secrets replaced.',
     [('1. binary, account, files (monitoring host)', r"""
# release binary from https://github.com/grafana/mcp-grafana/releases (lab binary reports 2.3.0, sha256 a2f7223b75e89898ccb839c301b4ba78c9a7825be1169cad22195035cefc71f3)
sudo install -d -m 0755 /usr/local/lib/mcp-grafana
sudo install -m 0755 -o root -g root mcp-grafana /usr/local/lib/mcp-grafana/mcp-grafana
sudo useradd --system --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin mcp-grafana
sudo install -d -m 0750 -o root -g mcp-grafana /etc/mcp-grafana
sudo install -m 0644 int-EXAMPLE-CA.crt /etc/mcp-grafana/site-ca.crt
"""), ('/etc/mcp-grafana/grafana-rw.env  (root:root 0600) - values from the secret manager, never typed on a command line', r"""
GRAFANA_URL=<your Grafana base URL>
GRAFANA_SERVICE_ACCOUNT_TOKEN=<secret: creds/apps/mcp-gateway/grafana-rw#token>      # Grafana Editor service account
MCP_GRAFANA_SERVER_TOKEN=<secret: creds/apps/mcp-gateway/grafana-rw#mcp_bearer>      # the bearer every caller must present
"""), ('/etc/systemd/system/mcp-grafana-rw.service  (root:root 0644)', r"""
[Unit]
Description=mcp-grafana READ-WRITE - reached only through nginx https://graph.int.example.internal/mcp-rw
Documentation=https://github.com/grafana/mcp-grafana
After=network-online.target docker.service
Wants=network-online.target

[Service]
Type=simple
User=mcp-grafana
Group=mcp-grafana
EnvironmentFile=/etc/mcp-grafana/grafana-rw.env
# Bound to the compose bridge gateway (172.18.0.1), not 127.0.0.1: nginx runs in a container on that bridge.
ExecStart=/usr/local/lib/mcp-grafana/mcp-grafana --transport streamable-http --address 172.18.0.1:8001 \
  --tls-ca-file /etc/mcp-grafana/site-ca.crt \
  --enabled-tools search,datasource,incident,prometheus,loki,alerting,dashboard,folder,oncall,asserts,pyroscope,navigation,tempo,annotations,rendering,snapshot,plugin,api,config,provisioning,docs,user,admin --usage-stats disabled --log-level warn
Restart=on-failure
RestartSec=5
IPAddressDeny=any
IPAddressAllow=localhost 172.18.0.0/16 10.1.0.80/32
MemoryHigh=192M
MemoryMax=256M
TasksMax=128
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true
PrivateDevices=true
ProtectKernelTunables=true
ProtectKernelModules=true
ProtectKernelLogs=true
ProtectControlGroups=true
ProtectClock=true
ProtectHostname=true
ProtectProc=invisible
RestrictSUIDSGID=true
RestrictNamespaces=true
RestrictRealtime=true
LockPersonality=true
MemoryDenyWriteExecute=true
SystemCallArchitectures=native
SystemCallFilter=@system-service
SystemCallFilter=~@privileged @resources
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX
CapabilityBoundingSet=
AmbientCapabilities=
UMask=0077

[Install]
WantedBy=multi-user.target
"""), ('nginx location (excerpt of /opt/monitoring/nginx/conf.d/default.conf, inside the graph.int server block)', r"""
location = /mcp-rw {
    allow 10.1.0.166;   # owui-a
    allow 10.1.0.167;   # owui-b
    deny all;
    proxy_pass http://172.18.0.1:8001/mcp;
    proxy_http_version 1.1;
    proxy_set_header Host 172.18.0.1:8001;
    proxy_set_header Origin "";
    proxy_set_header Connection "";
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_buffering off;
    proxy_read_timeout 60s;
    client_max_body_size 1m;
}
"""), r"""
sudo systemctl daemon-reload && sudo systemctl enable --now mcp-grafana-rw
sudo docker exec <nginx container> nginx -t && sudo docker exec <nginx container> nginx -s reload
"""],
     check='Live 2026-11-24: <code>mcp-grafana-rw</code> and <code>mcp-grafana</code> enabled + active, env file root 0600, CA file 0644, the compose bridge gateway is 172.18.0.1; from both app containers Grafana lists <b>89</b> tools (12.3). The lab allow list also names CORTEX hosts (.97/.98/.99), the old host .44 and the admin workstation; keep only what your site needs.',
     nv=False,
     note='The installed binary reports <b>2.3.0</b>; both unit descriptions were corrected from v2.0.2 to v2.3.0 in OP #1088. Record the version you install. The read-only sibling <code>mcp-grafana.service</code> (Viewer account <code>creds/apps/mcp-gateway/grafana-ro</code>, <code>--disable-write --disable-api</code>, :8000, nginx <code>/mcp</code>) is not used by Open WebUI. Open WebUI sends the bearer as the connection key and the Grafana service-account token in the <code>X-Grafana-Service-Account-Token</code> header (46.1).')
step('50.2', 'Platform MCP server: SonarQube (sonarqube-mcp-server, read-write instance used by Open WebUI)',
     'Open WebUI connection #1 (<code>https://sonar.int.example.internal/mcp-rw</code>) is SonarSource\'s MCP server jar in HTTP mode on the SonarQube host, behind SonarQube\'s own nginx. It holds <b>no SonarQube credential</b>: every request carries the caller\'s SonarQube user token as the bearer. Files below are the live ones (read-only, 2026-11-24).',
     [('1. Java, account, jar (SonarQube host)', r"""
sudo apt-get install -y openjdk-21-jre-headless                       # lab 21.0.13.1+2-1~24.04.1
sudo useradd --system --home-dir /var/lib/sonarqube-mcp --shell /usr/sbin/nologin sonarqube-mcp
sudo install -d -m 0755 /opt/sonarqube-mcp-server
# jar from SonarSource (https://github.com/SonarSource/sonarqube-mcp-server releases); check its .sha256/.asc
sudo install -m 0644 sonarqube-mcp-server-1.33.0.5260.jar /opt/sonarqube-mcp-server/
sha256sum /opt/sonarqube-mcp-server/sonarqube-mcp-server-1.33.0.5260.jar     # lab: 10588a1c895560fc71c2ba2456108ff2c2d64583fa69aa00bcba8603de9d044d
sudo install -d -m 0700 -o sonarqube-mcp -g sonarqube-mcp /var/lib/sonarqube-mcp-rw /var/lib/sonarqube-mcp-rw/tmp
"""), ('/etc/systemd/system/sonarqube-mcp-rw.service  (root:root 0644)', r"""
[Unit]
Description=SonarQube MCP server READ-WRITE (loopback HTTP :8096, nginx /mcp-rw)
After=network-online.target sonarqube.service
Wants=network-online.target

[Service]
Type=simple
User=sonarqube-mcp
Group=sonarqube-mcp
Environment=STORAGE_PATH=/var/lib/sonarqube-mcp-rw
Environment=SONARQUBE_URL=http://127.0.0.1:9000
Environment=SONARQUBE_TRANSPORT=http
Environment=SONARQUBE_HTTP_HOST=127.0.0.1
Environment=SONARQUBE_HTTP_PORT=8096
Environment=SONARQUBE_READ_ONLY=false
Environment=SONARQUBE_TOOLSETS=agentic-readiness,analysis,coverage,dependency-risks,duplications,issues,languages,measures,portfolios,projects,quality-gates,rules,security-hotspots,sources,system,webhooks
ExecStart=/usr/lib/jvm/java-21-openjdk-amd64/bin/java -Xms64m -Xmx768m -XX:+ExitOnOutOfMemoryError -XX:+UseSerialGC -Djava.io.tmpdir=/var/lib/sonarqube-mcp-rw/tmp -jar /opt/sonarqube-mcp-server/sonarqube-mcp-server-1.33.0.5260.jar
Restart=on-failure
RestartSec=10
# SonarQube is a release gate: this unit yields to it.
Nice=10
CPUWeight=50
CPUQuota=150%
MemoryHigh=1000M
MemoryMax=1200M
TasksMax=256
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true
PrivateDevices=true
ProtectKernelTunables=true
ProtectKernelModules=true
ProtectControlGroups=true
RestrictSUIDSGID=true
LockPersonality=true
RestrictNamespaces=true
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX
CapabilityBoundingSet=
ReadWritePaths=/var/lib/sonarqube-mcp-rw
UMask=0077

[Install]
WantedBy=multi-user.target
"""), ('nginx location (excerpt of /etc/nginx/sites-available/sonarqube, inside the 443 server block)', r"""
location = /mcp-rw {
    allow 10.1.0.166;   # owui-a
    allow 10.1.0.167;   # owui-b
    deny all;
    proxy_pass http://127.0.0.1:8096/mcp;
    proxy_http_version 1.1;
    proxy_set_header Host 127.0.0.1:8096;
    proxy_set_header Origin "";
    proxy_set_header Connection "";
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto https;
    proxy_buffering off;
    proxy_cache off;
    proxy_read_timeout 60s;
    client_max_body_size 1m;
}
"""), r"""
sudo systemctl daemon-reload && sudo systemctl enable --now sonarqube-mcp-rw
sudo nginx -t && sudo systemctl reload nginx
"""],
     check='Live 2026-11-24: <code>sonarqube-mcp-rw</code> and <code>sonarqube-mcp</code> enabled + active, state dir 0700 sonarqube-mcp; from both app containers SonarQube lists <b>29</b> tools (12.3). The lab allow list also names CORTEX hosts, the old host and the admin workstation.',
     nv=False,
     note='The previous jar <code>sonarqube-mcp-server-1.31.0.4891.jar</code> (with .sha256/.asc) is still in <code>/opt/sonarqube-mcp-server</code>; 1.33.0.5260 has no .sha256/.asc beside it, so record its hash at install. The live site has <b>one</b> <code>location = /mcp-rw</code> block (<code>nginx -T</code>, OP #1088). The “second block” in the OP #1080 audit was an old backup (<code>sonarqube.bak-20261104-rw</code>, allows only .97/.98) that nginx never loaded; the five backups were moved to <code>/etc/nginx/backup-pre-1088/</code>. Proof 2026-11-24: <code>/mcp-rw</code> answers 401 (no token) from owui-a and the admin workstation, 403 from the monitoring host. The read-only sibling (<code>sonarqube-mcp.service</code>, :8095, nginx <code>/mcp</code>) is not used by Open WebUI.')
end()

# ------------------------------------------------------------------ 51
section('s51', '51', 'MCP VM: VM, NVIDIA driver (GPU box only), Docker, service accounts, firewall, node_exporter',
        'Ubuntu 24.04.5 LTS, kernel 6.8.0-149-generic, Secure Boot on. Lab VM: ollama-1, vm-15032 on esxi-6, 16 vCPU / 64 GB (fully reserved) / 500 GB vSAN, EFI. Joined to AD with SSSD and baselined like every DevNet host (Salt minion, Wazuh agent, rsyslog); those are fleet steps, not part of this guide.')
step('51.1', 'VM settings for two passed-through L4 GPUs',
     'GPU passthrough needs the whole memory reserved and a large 64-bit MMIO window (each L4 has a 32 GB BAR). In the lab, Dynamic DirectPath failed at power-on with "devices not available on host"; <b>Fixed-ID DirectPath</b> (device backing id + systemId from the cluster) worked. The VM cannot vMotion: shut it down before any maintenance on its host.',
     [('VM advanced settings (vSphere)', r"""
memoryReservationLockedToMax = TRUE          # "Reserve all guest memory"
pciPassthru.use64bitMMIO     = TRUE
pciPassthru.64bitMMIOSizeGB  = 128
# two PCI devices: NVIDIA AD104GL [L4] 10de:27b8 (lab host PCI 0000:5e:00.0 and 0000:87:00.0, esxi-6 slots 2 and 7)
"""), ('in the guest', r"""
lspci -nn | grep -i nvidia
"""),],
     check='Two lines <code>3D controller [0302]: NVIDIA Corporation AD104GL [L4] [10de:27b8]</code> (lab: <code>03:00.0</code> and <code>03:01.0</code>).',
     nv=False,
     note='Facts from memory <code>project-ollama-1-gpu-vm</code> (built 2026-10-09) and today\'s <code>lspci</code>. The esxi-6 "Loading BIOS Drivers" POST hang seen during that build was the DIMM population, not the GPUs.')
step('51.2', 'NVIDIA driver (Canonical-signed, so Secure Boot keeps working)',
     'The <code>-open</code> kernel modules from the Ubuntu archive are signed by Canonical, so they load with Secure Boot on and need no DKMS or MOK enrolment. "Headless, no DKMS" keeps X and the build toolchain off a server. <b>There is no system-wide CUDA toolkit</b>: Ollama ships its own CUDA runtime libraries (<code>/usr/local/lib/ollama/cuda_v12</code>, <code>cuda_v13</code>); the driver package supplies <code>libcuda</code>.',
     [r"""
sudo apt-get update
sudo apt-get install -y nvidia-headless-no-dkms-615-server-open linux-modules-nvidia-615-server-open-generic nvidia-utils-615-server
sudo reboot
"""],
     check='<code>nvidia-smi --query-gpu=name,driver_version,memory.total --format=csv</code> lists two <code>NVIDIA L4, 615.71.09, 23034 MiB</code>; <code>mokutil --sb-state</code> = <code>SecureBoot enabled</code>; <code>cat /proc/driver/nvidia/version</code> says "Open Kernel Module ... 615.71.09". Measured 2026-11-24.',
     nv=True,
     note='<b>Pin level:</b> the driver <i>series</i> (615-server) is pinned by package name; the point release follows the Ubuntu archive (unattended-upgrades has no blacklist on this host, so a driver update can arrive with a kernel update; after it, reboot and re-run the check). Installed packages measured: <code>nvidia-headless-no-dkms-615-server-open 615.71.09-0ubuntu0.24.04.2</code>, <code>linux-modules-nvidia-615-server-open-generic 6.8.0-149.149</code>, <code>nvidia-utils-615-server</code>, <code>libnvidia-compute-615-server</code>. <b>Persistence mode is off</b> (<code>nvidia-persistenced --no-persistence-mode</code>, the package default); that is deliberate, so idle GPUs drop to P8 (about 15 W each). <b>nvidia-container-toolkit is NOT installed</b> and Docker has only the <code>runc</code> runtime: no container on this host uses a GPU. Install it only if you add a GPU container. Exact install command reconstructed from the package list; the step is tagged because the lab did not record the original command line.')
step('51.3', 'Docker engine (Ubuntu packages) and buildx',
     'The containers here (Veeam MCP, mcp-clickhouse, the two terminals) are built locally from source, so buildx is needed. Ubuntu\'s <code>docker.io</code> is used, not Docker CE; no <code>/etc/docker/daemon.json</code>.',
     [r"""
sudo apt-get install -y docker.io docker-buildx
sudo systemctl enable --now docker
# do NOT add admin users to the docker group; every docker command in this guide runs with sudo
"""],
     check='<code>sudo docker info</code>: Storage Driver <code>overlayfs</code>, Cgroup Driver <code>systemd</code>, Cgroup Version 2, Default Runtime <code>runc</code>. Measured versions: docker.io 29.1.3-0ubuntu3~24.04.2, containerd 2.2.1, docker-buildx 0.30.1.',
     nv=True,
     note='Installing docker-buildx on a live host: use <code>NEEDRESTART_MODE=l</code> so nothing is restarted behind your back (lesson from OP #1065). Docker follows the Ubuntu archive (not pinned).')
step('51.4', 'Service accounts and groups',
     'One locked system account per service, so a compromise of one bridge cannot read another\'s key. The uid/gid numbers below are what the lab got; only <b>10001</b> matters (the terminal containers run as uid 10001 and the bind-mounted secret files are group 10001).',
     [r"""
sudo useradd --system --home-dir /var/lib/burp-mcp --create-home --shell /usr/sbin/nologin burp-mcp
sudo useradd --system --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin \
     --comment "Kali MCP bridge (OP 1053)" kali-mcp-bridge
sudo useradd --system --no-create-home --shell /usr/sbin/nologin wazuh-bridge
sudo useradd --system --home-dir /var/lib/openwebui-ops-broker --shell /usr/sbin/nologin owui-ops-broker
sudo useradd --system --no-create-home --home-dir / --shell /bin/sh owui-ops-diag        # ForceCommand needs a real shell
sudo useradd --system --no-create-home --home-dir / --shell /usr/sbin/nologin owui-ops-file
sudo usermod -aG owui-ops-broker owui-ops-diag
sudo groupadd -g 10001 owui-container-runtime                                         # terminals: secret files + egress socket
# owui-ops-relay is created in 8.3; ollama by the Ollama installer (52.1); prometheus by the node_exporter package (51.6)
"""],
     check='<code>getent passwd burp-mcp kali-mcp-bridge wazuh-bridge owui-ops-broker owui-ops-diag owui-ops-file</code> shows the six accounts with the shells above; <code>getent group owui-container-runtime</code> = <code>owui-container-runtime:x:10001:</code>; <code>getent group owui-ops-broker</code> lists <code>owui-ops-diag</code>. Measured on the lab host.',
     nv=False,
     note='The lab uids were burp-mcp 995, wazuh-bridge 993, owui-ops-broker 990, owui-ops-diag 988, owui-ops-file 987, kali-mcp-bridge 986, owui-ops-relay 985. <b>Ghidra and JADX run as the AD user <code>labadmin</code></b> (54.x): that ties two services to a person\'s account and to SSSD being up. It is documented as built; moving them to a system account (e.g. <code>re-mcp</code>) and re-owning <code>/srv/reverse-engineering</code> and <code>/var/cache/jadx-mcp</code> is a recommended clean-up, not done.')
step('51.5', 'Firewall (ufw): the complete rule set on the MCP VM',
     'Everything else on this host is loopback-only. The only network listeners are SSH, Ollama, the sidecar ingress and the two exporters.',
     [r"""
sudo ufw allow 22/tcp
sudo ufw allow from 10.1.5.0/16 to any port 11434 proto tcp comment 'ollama internal'
sudo ufw allow from 10.0.0.0/8     to any port 11434 proto tcp comment 'ollama internal/vpn/k8s'
sudo ufw allow from 10.1.0.80 to any port 9835 proto tcp comment 'AI exporter scrape'
sudo ufw allow from 10.1.2.201 to any port 9835 proto tcp comment 'AI exporter scrape'
sudo ufw allow from 10.1.2.202 to any port 9835 proto tcp comment 'AI exporter scrape'
sudo ufw allow from 10.1.0.166 to any port 8443 proto tcp comment 'owui-a -> sidecar ingress (#1055)'
sudo ufw allow from 10.1.0.167 to any port 8443 proto tcp comment 'owui-b -> sidecar ingress (#1055)'
sudo ufw allow from 10.1.0.80 to any port 9100 proto tcp comment 'Prometheus node exporter (#1067)'
sudo ufw allow from 10.1.0.80 to any port 8443 proto tcp comment 'Prometheus blackbox -> sidecar ingress /healthz,/ollama only (#1067)'
sudo ufw enable
sudo ufw status numbered
"""],
     check='Measured 2026-11-24 after OP #1076, 11 rules: [1] 22/tcp Anywhere, [2]-[3] 11434 from 10.1.5.0/16 and 10.0.0.0/8, [4]-[6] 9835 from .202.80, .50.201, .50.202, [7]-[8] 8443 from .166 and .167, [9] 9100 from .202.80, [10] 8443 from .202.80, [11] 22/tcp (v6). No 80/443 rule.',
     nv=False,
     note='The two 80,443 rules of the retired single-box Open WebUI were deleted from the live host on 2026-11-24 (OP #1076) after <code>ss -ltnp</code> showed no listener on 80/443 and nginx had only the <code>.44:8443</code> server; do not add them back. 11434 is open to the whole /16 and 10/8 because CORTEX, the GB10 tooling and Claude/Codex seats call Ollama directly; tightening it is a separate decision. The Burp tunnel adds one iptables OUTPUT rule of its own (53.2), outside ufw.')
step('51.6', 'node_exporter',
     'Host metrics for the DevNet Prometheus (.202.80, job added in OP #1067). Ubuntu archive package, default arguments.',
     [r"""
sudo apt-get install -y --no-install-recommends prometheus-node-exporter
cat /etc/default/prometheus-node-exporter        # ARGS="" (package default, unchanged)
"""],
     check='<code>systemctl is-active prometheus-node-exporter</code> = active, listening <code>*:9100</code>; package <code>1.7.0-1ubuntu0.3</code>; from .202.80 <code>curl -s http://10.1.0.44:9100/metrics | head</code> returns metrics. Measured.',
     nv=False)
end()

# ------------------------------------------------------------------ 52
section('s52', '52', 'GPU box (lab: the MCP VM): Ollama, preload, idle unload, models, GPU exporter',
        'Everything in 52 belongs on the box with the GPU (OLLAMA_GPU_HOST). In the lab that is the MCP VM ollama-1; at a site with a separate GPU box, run 52 there and point the <code>/ollama/</code> location of 8.1 at it (8 intro, 50).')
step('52.1', 'Install Ollama at a pinned version',
     'The official install script puts the binary in <code>/usr/local/bin/ollama</code>, its GPU libraries in <code>/usr/local/lib/ollama</code>, creates the <code>ollama</code> user and the unit below. Pin the version with <code>OLLAMA_VERSION</code>; Ollama never updates itself.',
     [r"""
curl -fsSL https://ollama.com/install.sh -o /tmp/ollama-install.sh      # read it before running it
sudo OLLAMA_VERSION=0.40.16 sh /tmp/ollama-install.sh
ollama --version
""", ('/etc/systemd/system/ollama.service  (root:root 0644) - as written by the installer', r"""
[Unit]
Description=Ollama Service
After=network-online.target

[Service]
ExecStart=/usr/local/bin/ollama serve
User=ollama
Group=ollama
Restart=always
RestartSec=3
Environment="PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:/snap/bin"

[Install]
WantedBy=default.target
""")],
     check='<code>ollama --version</code> = <code>ollama version is 0.40.16</code>; <code>ls /usr/local/lib/ollama</code> shows <code>cuda_v12</code> and <code>cuda_v13</code>. Measured.',
     nv=True,
     note='Tagged because the install command line was not recorded (the unit file and versions are measured). History: 0.40.2 at build (2026-10-09), 0.40.3 by 10-25, 0.40.16 since OP #777 (2026-11-15). Upgrade = re-run the script with a new <code>OLLAMA_VERSION</code>; the drop-in in 52.2 survives.')
step('52.2', 'Ollama settings (drop-in)',
     '<code>OLLAMA_HOST=0.0.0.0:11434</code> so the GB10-era clients and the sidecar ingress can reach it; <code>KEEP_ALIVE=30m</code> so idle models leave VRAM (power: 2x L4 drop from about 33 W to 15 W each); flash attention + q8_0 KV cache halve KV memory; a 16k default context. <code>OLLAMA_NUM_PARALLEL</code> and <code>OLLAMA_MAX_LOADED_MODELS</code> are <b>not set</b> (Ollama defaults).',
     [('/etc/systemd/system/ollama.service.d/override.conf  (root:root 0644)', r"""
[Service]
Environment="OLLAMA_HOST=0.0.0.0:11434"
Environment="OLLAMA_KEEP_ALIVE=30m"
Environment="OLLAMA_FLASH_ATTENTION=1"
Environment="OLLAMA_KV_CACHE_TYPE=q8_0"
Environment="OLLAMA_CONTEXT_LENGTH=16384"
"""), r"""
sudo systemctl daemon-reload && sudo systemctl restart ollama
curl -s http://127.0.0.1:11434/api/version
"""],
     check='<code>{"version":"0.40.16"}</code>; <code>ss -ltn</code> shows <code>*:11434</code>; <code>systemctl show ollama -p DropInPaths</code> = the override. Measured.',
     nv=False,
     note='Clients can still override keep_alive per request: CORTEX and the Open WebUI model rows send <code>keep_alive -1</code> (pin forever). That is why 52.3 exists.')
step('52.3', 'Boot preload and idle unloader',
     'Preload warms the fast models after boot; the idle unloader frees VRAM after 30 min with no inference even if a client pinned a model with <code>keep_alive -1</code>. Health checks (<code>/api/tags</code>, <code>/api/ps</code>) do not count as use.',
     [('/usr/local/sbin/ollama-preload  (root:root 0755)', r"""
#!/bin/sh
# Warm Ollama models at boot; they unload after 30m idle (power saving).
MODELS="gemma4:e4b"
for i in $(seq 1 60); do curl -sf http://127.0.0.1:11434/api/tags >/dev/null && break; sleep 2; done
for m in $MODELS; do
  curl -sf -m 600 http://127.0.0.1:11434/api/generate -d "{\"model\":\"$m\",\"keep_alive\":\"30m\",\"options\":{\"num_ctx\":16384}}" >/dev/null \
    && logger -t ollama-preload "loaded $m" || logger -t ollama-preload "FAILED to load $m"
done
"""), ('/etc/systemd/system/ollama-preload.service  (root:root 0644)', r"""
[Unit]
Description=Preload Ollama models into GPU memory
After=ollama.service network-online.target
Wants=ollama.service network-online.target

[Service]
Type=oneshot
ExecStart=/usr/local/sbin/ollama-preload
RemainAfterExit=yes
TimeoutStartSec=1200

[Install]
WantedBy=multi-user.target
"""), ('/usr/local/sbin/ollama-idle-unload  (root:root 0755)', r"""
#!/bin/sh
# Unload Ollama models after IDLE seconds without inference requests, even if a client
# pinned them with keep_alive=-1 (CORTEX does). Health checks (/api/tags, /api/ps) do not count.
IDLE="${IDLE:-1800}"
now=$(date +%s)
loaded=$(curl -sf -m 5 http://127.0.0.1:11434/api/ps | python3 -c "import json,sys;print(\" \".join(m[\"name\"] for m in json.load(sys.stdin).get(\"models\",[])))") || exit 0
[ -z "$loaded" ] && exit 0
last=$(journalctl -u ollama --since "-$((IDLE/60+10))min" -o short-unix --no-pager 2>/dev/null | grep -E "POST +\"?/api/(generate|chat|embed|embeddings)\"?" | grep -v "ollama-idle-unload" | tail -1 | cut -d. -f1)
if [ -n "$last" ] && [ $((now-last)) -lt "$IDLE" ]; then exit 0; fi
for m in $loaded; do
  curl -sf -m 60 -A ollama-idle-unload http://127.0.0.1:11434/api/generate -d "{\"model\":\"$m\",\"keep_alive\":0}" >/dev/null && logger -t ollama-idle-unload "unloaded $m (idle >= ${IDLE}s)"
done
"""), ('/etc/systemd/system/ollama-idle-unload.service and .timer  (root:root 0644)', r"""
# ollama-idle-unload.service
[Unit]
Description=Unload idle Ollama models (power saving)
After=ollama.service

[Service]
Type=oneshot
ExecStart=/usr/local/sbin/ollama-idle-unload

# ollama-idle-unload.timer
[Unit]
Description=Check every 5 min for idle Ollama models

[Timer]
OnBootSec=10min
OnUnitActiveSec=5min
AccuracySec=30s

[Install]
WantedBy=timers.target
"""), r"""
sudo systemctl daemon-reload
sudo systemctl enable ollama-preload.service ollama-idle-unload.timer
sudo systemctl start ollama-idle-unload.timer
"""],
     check='<code>systemctl is-enabled ollama-preload ollama-idle-unload.timer</code> = enabled, enabled; <code>journalctl -t ollama-idle-unload</code> shows "unloaded ..." lines after 30 idle minutes. Files measured on the lab host.',
     nv=False,
     note='<code>MODELS</code> must list only models that 52.4 pulls, or every boot logs "FAILED to load". Until 2026-11-24 it also named the removed <code>qwen3-coder:30b</code> and <code>deepseek-coder-v2:16b</code>; OP #1076 cut it to <code>gemma4:e4b</code> on the live host (<code>bash -n</code> clean; previous file kept as <code>ollama-preload.pre-1076</code>).')
step('52.4', 'Pull the models',
     'The model store is <code>/usr/share/ollama/.ollama/models</code> (16 GB today). Verify a community model by digest and by <code>ollama show</code>, never by its name (OP #1020: one "9B" upload was a relabelled Llama 3.2 3B).',
     [r"""
ollama pull llama3.2:3b
ollama pull gemma4:e4b
ollama pull tranhuythang9999/deepseek-v4-pro-9b-heretic:q6k
ollama list
ollama show tranhuythang9999/deepseek-v4-pro-9b-heretic:q6k | head -12     # architecture qwen35, ~8.95B
"""],
     check='Measured 2026-11-24 (<code>/api/tags</code>): <code>llama3.2:3b</code> 2.0 GB digest <code>a80c4f17acd5</code>; <code>gemma4:e4b</code> 6.6 GB <code>dc35e8d9c606</code>; <code>tranhuythang9999/deepseek-v4-pro-9b-heretic:q6k</code> 8.0 GB <code>00b0cfb79656</code>. Exactly 3 models, matching the 12.1 check from the app nodes.',
     nv=False,
     note='Tags are "latest at pull time": a later pull of the same tag can fetch a different digest. Record the digests above and compare after a rebuild. Earlier models (qwen3-coder:30b, deepseek-coder-v2:16b, mattcapalbo1432/qwen38-obliterated-cyber, rinibr20 relabel) were removed before this date; do not re-pull them without a reason. Do not deactivate or re-grant these in Open WebUI from here: model visibility lives in Open WebUI (rulings in memory <code>project-open-webui-chat</code>).')
step('52.5', 'GPU and Ollama exporter (gb10-ai-exporter) as fixed in OP #1067',
     'Our own exporter (same code as on the GB10 nodes): GPU temperature, power, utilisation, clocks and P-state from <code>nvidia-smi</code>, Ollama inventory and request counters, served on :9835 for Prometheus .202.80 (job <code>ollama-ai</code>), metrics-1 Telegraf .50.201 and Home Assistant .50.202. A systemd watchdog and a once-a-minute check restart it if it wedges.',
     [('1. Copy the code from <code>Scripts/owui-ha/configs/ollama1/</code> on the admin workstation (<code>gb10_ai_exporter.py</code> sha256 <code>b663b39e…</code> and <code>gb10-ai-exporter-watchdog.sh</code> sha256 <code>d8915030…</code>, copied from the live host 2026-11-24, OP #1076; the two #1067 fixes are already in it)', r"""
sudo install -d -m 0755 /opt/gb10-ai-exporter
sudo install -m 0755 gb10_ai_exporter.py /opt/gb10-ai-exporter/gb10_ai_exporter.py
sudo install -m 0755 gb10-ai-exporter-watchdog.sh /opt/gb10-ai-exporter/gb10-ai-exporter-watchdog.sh
# OP #1067 fixes already in that copy (for reference; the older ~/example-monitoring copy lacks them):
#   - process name = the LAST column:  "name": parts[-1]      (was parts[8] = the 'ofa' column)
#   - add gpu=p["gpu"] to the labels of gb10_gpu_process_sm_percent and gb10_gpu_process_memory_percent
#     (2 GPUs otherwise produce duplicate series and Prometheus drops samples)
sha256sum /opt/gb10-ai-exporter/gb10_ai_exporter.py     # lab live: b663b39ed621da52ced155217227301b572ea16b1cdc84a421c73168b0ed2b2f
"""), ('2. /etc/systemd/system/gb10-ai-exporter.service  (root:root 0644)', r"""
[Unit]
Description=GB10 AI Metrics Exporter (GPU + Ollama)
After=ollama.service network-online.target
Wants=network-online.target
# Never stop retrying: Restart=always with a 10 s gap.
StartLimitIntervalSec=0

[Service]
Type=notify
NotifyAccess=main
User=root
ExecStart=/usr/bin/python3 /opt/gb10-ai-exporter/gb10_ai_exporter.py
Restart=always
RestartSec=10
# The exporter pings WATCHDOG=1 only after a real GET of its own /health
# succeeds and the collector is fresh; miss 60 s of pings and systemd kills it.
WatchdogSec=60
# SIGKILL rather than the default SIGABRT: no core dump for a hung exporter.
WatchdogSignal=SIGKILL
TimeoutStartSec=90
TimeoutStopSec=15
Environment=EXPORTER_PORT=9835
Environment=PYTHONUNBUFFERED=1
# Per-host options (2026-10-15), optional: EXPORTER_OLLAMA_UNIT, EXPORTER_OPENWEBUI_DB, EXPORTER_OPENWEBUI_TZ ...
# Absent on the GB10s (the leading "-"), which therefore run exactly as before. ollama-1: hosts/ollama-1.env.
EnvironmentFile=-/etc/default/gb10-ai-exporter

[Install]
WantedBy=multi-user.target
"""), ('3. /etc/default/gb10-ai-exporter  (root:root 0644; no secrets). On a rebuild only the first line is needed: the Open WebUI database it used to read is gone', r"""
EXPORTER_OLLAMA_UNIT=ollama
# OP #1067 2026-11-24: old .44 Open WebUI stopped at the owui-ha cutover; chat is monitored by platform-probes/owui-* jobs
#EXPORTER_OPENWEBUI_DB=/var/lib/open-webui/webui.db
#EXPORTER_OPENWEBUI_REFRESH_SECONDS=60
#EXPORTER_OPENWEBUI_TZ=America/Denver
"""), ('4. watchdog: /etc/systemd/system/gb10-ai-exporter-watchdog.service and .timer  (root:root 0644)', r"""
# gb10-ai-exporter-watchdog.service
[Unit]
Description=GB10 AI exporter watchdog (restart after 3 failed /metrics checks)
After=gb10-ai-exporter.service

[Service]
Type=oneshot
ExecStart=/opt/gb10-ai-exporter/gb10-ai-exporter-watchdog.sh
Environment=WATCHDOG_FAIL_LIMIT=3
Environment=WATCHDOG_STALE_SECONDS=120
RuntimeDirectory=gb10-ai-exporter-watchdog
RuntimeDirectoryMode=0700
RuntimeDirectoryPreserve=yes
TimeoutStartSec=60

# gb10-ai-exporter-watchdog.timer
[Unit]
Description=Check the GB10 AI exporter every minute

[Timer]
OnBootSec=2min
OnUnitActiveSec=1min
AccuracySec=5s

[Install]
WantedBy=timers.target
"""), r"""
sudo systemctl daemon-reload
sudo systemctl enable --now gb10-ai-exporter.service gb10-ai-exporter-watchdog.timer
"""],
     check='Measured after the #1067 fix: unit active, NRestarts 0; <code>curl -s 127.0.0.1:9835/metrics</code> has 46 <code>gb10_*</code> lines incl. both GPU temperatures and <code>gb10_ollama_up 1</code>, 0 <code>openwebui_*</code> lines, 0 duplicate series; Prometheus <code>up{job="ollama-ai"}</code> = 1.',
     nv=False,
     note='The deploy helper <code>deploy-gb10-exporter.sh</code> in the same repo did the original install (<code>NODE_EXPORTER=0 SCRAPERS="10.1.0.80 10.1.2.201 10.1.2.202"</code>); it also writes ufw rules for the scrapers (51.5). The fixed exporter and watchdog are saved in <code>Scripts/owui-ha/configs/ollama1/</code> (same sha256 as live); <code>~/example-monitoring</code> still holds the older pre-#1067 copy, so use the configs copy for a rebuild.')
end()

# ------------------------------------------------------------------ 53
section('s53', '53', 'MCP VM: Burp Suite MCP (bridge + tunnel to WinDesk3, OP #498)',
        'Burp Suite Pro runs on the Windows workstation WinDesk3 (10.1.0.17) with PortSwigger\'s MCP extension, which serves legacy SSE on <code>127.0.0.1:9876</code> <b>with no auth</b>. An SSH local forward brings that port to this host\'s loopback; mcpo turns it into an OpenAPI tool server on 127.0.0.1:8790 with a bearer key; the ingress publishes it as <code>/burp/</code>.')
step('53.1', 'Python environment: mcpo 0.0.20 from a hash-locked lock file',
     'mcpo 0.0.20 (2026-02-27) breaks with later mcp/fastapi releases, so its dependencies were resolved as of 2026-03-15 and locked with hashes. The same lock file serves the Kali bridge (56.1): <code>cmp</code> says identical.',
     [r"""
# on a build machine with uv: resolve once, with hashes, as of a fixed date
echo 'mcpo==0.0.20' > req.in
uv pip compile req.in --generate-hashes --exclude-newer 2026-03-15 --python-version 3.12 -o requirements.lock
#  (first line of the lab lock: "# mcpo 0.0.20 (2026-02-27) breaks with later mcp/fastapi; resolved with uv --exclude-newer 2026-03-15 (OP #498)")
# on the MCP VM
sudo install -d -m 0755 /opt/burp-mcp
sudo install -m 0644 requirements.lock /opt/burp-mcp/requirements.lock
sudo python3 -m venv /opt/burp-mcp/venv                     # python3-venv 3.12.3 (Ubuntu)
sudo /opt/burp-mcp/venv/bin/pip install --no-deps --require-hashes -r /opt/burp-mcp/requirements.lock
sudo /opt/burp-mcp/venv/bin/python -c 'import importlib.metadata as m; print(m.version("mcpo"), m.version("mcp"))'
"""],
     check='Prints <code>0.0.20 1.26.0</code>. Lab lock: sha256 <code>d2f960095e579cb195eb4a533c2ca0399d4f211af26f3f5b9355d94dea4d5f31</code>, 532 hash lines; resolved set (measured): fastapi 0.135.1, starlette 0.52.1, uvicorn 0.41.0, pydantic 2.12.5, pydantic-core 2.41.5, httpx 0.28.1, httpx-sse 0.4.3, sse-starlette 3.3.2, cryptography 46.0.5, pyjwt 2.12.1 and 30 more.',
     nv=True,
     note='The lab venv was created with <code>--without-pip</code> and filled from outside, so the exact install command was not recorded; the lock file and the resulting versions are measured. Keep a copy of the lab lock (copy <code>/opt/burp-mcp/requirements.lock</code> off the host): re-resolving later with the same date gives the same pins only if no package yanked a release.')
step('53.2', 'SSH tunnel to WinDesk3',
     'The tunnel account on WinDesk3 can do nothing except forward to <code>127.0.0.1:9876</code>. On this host an iptables owner rule makes the forwarded port usable only by uid <code>burp-mcp</code>, so other local users must go through the bearer-protected bridge.',
     [('1. Key pair (once; private half to Vault <code>creds/apps/burp-mcp</code> #tunnel_ssh_private_key, public half #tunnel_ssh_public_key)', r"""
sudo -u burp-mcp install -d -m 0700 /var/lib/burp-mcp/.ssh
sudo -u burp-mcp ssh-keygen -t ed25519 -N '' -C 'burp-mcp-tunnel@ollama-1' -f /var/lib/burp-mcp/.ssh/id_ed25519
sudo -u burp-mcp ssh-keyscan -t ed25519 10.1.0.17 | sudo -u burp-mcp tee /var/lib/burp-mcp/.ssh/known_hosts   # compare with the WinDesk3 host key out of band
"""), ('2. WinDesk3: one line in C:\\ProgramData\\ssh\\administrators_authorized_keys (the tunnel logs in as claude_admin, an administrator)', r"""
from="10.1.0.44",restrict,port-forwarding,permitopen="127.0.0.1:9876",command="cmd.exe /c exit 1" ssh-ed25519 <BURP_TUNNEL_PUBLIC_KEY> burp-mcp-tunnel@ollama-1 OP498
"""), ('3. /etc/systemd/system/burp-mcp-tunnel.service  (root:root 0644)', r"""
# OpenProject #498: forward WinDesk3 Burp MCP (127.0.0.1:9876 there, loopback-only, no auth)
# to 127.0.0.1:9876 here. The key is restricted on WinDesk3 (administrators_authorized_keys,
# comment OP498) to from=10.1.0.44 and permitopen=127.0.0.1:9876 only, no command.
# Only uid burp-mcp may connect to the local end (iptables owner rule below); everything
# else must go through burp-mcp-bridge (bearer key).
[Unit]
Description=Burp MCP ssh forward to WinDesk3 (OP #498)
After=network-online.target
Wants=network-online.target

[Service]
User=burp-mcp
Group=burp-mcp
ExecStartPre=+/bin/sh -c 'iptables -w -C OUTPUT -o lo -p tcp -d 127.0.0.1 --dport 9876 -m owner ! --uid-owner burp-mcp -j REJECT --reject-with tcp-reset 2>/dev/null || iptables -w -I OUTPUT 1 -o lo -p tcp -d 127.0.0.1 --dport 9876 -m owner ! --uid-owner burp-mcp -j REJECT --reject-with tcp-reset'
ExecStart=/usr/bin/ssh -N -i /var/lib/burp-mcp/.ssh/id_ed25519 -o IdentitiesOnly=yes -o BatchMode=yes -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 -o ServerAliveCountMax=3 -o StrictHostKeyChecking=yes -o UserKnownHostsFile=/var/lib/burp-mcp/.ssh/known_hosts -o ClearAllForwardings=no -L 127.0.0.1:9876:127.0.0.1:9876 claude_admin@10.1.0.17
Restart=always
RestartSec=15
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes

[Install]
WantedBy=multi-user.target
""")],
     check='<code>sudo iptables -S OUTPUT | grep 9876</code> = <code>-A OUTPUT -d 127.0.0.1/32 -o lo -p tcp -m tcp --dport 9876 -m owner ! --uid-owner 995 -j REJECT --reject-with tcp-reset</code>; <code>ss -ltn</code> shows <code>127.0.0.1:9876</code> owned by ssh; on WinDesk3 the authorized_keys line is exactly as above (all measured 2026-11-24).',
     nv=False,
     note='The unit comment says "no command" but the live WinDesk3 line carries <code>command="cmd.exe /c exit 1"</code> as an extra guard; the line above is the live one. Fingerprint of the lab key: <code>SHA256:NgAz3XCWb8SycP6QSiJ9GIWYXU/jfmApbWOmxOberjU</code>.')
step('53.3', 'mcpo bridge',
     'The bearer key reaches mcpo as a systemd credential (not in the environment, not readable by other users); mcpo still receives it in argv, but only inside its own process image under a dedicated user.',
     [('1. Key file (from Vault <code>creds/apps/burp-mcp</code> #api_key, written via stdin, never on a command line)', r"""
sudo install -d -m 0700 -o root -g root /etc/burp-mcp
# vault kv get -field=api_key creds/apps/burp-mcp | sudo install -m 0600 -o root -g root /dev/stdin /etc/burp-mcp/api_key
"""), ('2. /opt/burp-mcp/run-mcpo.py  (root:root 0755, sha256 4b869695…)', r"""
#!/opt/burp-mcp/venv/bin/python
"""+'"""'+r"""Burp Suite MCP bridge for Open WebUI (OpenProject #498).

Burp's MCP extension on WinDesk3 serves legacy SSE on 127.0.0.1:9876 with no auth.
burp-mcp-tunnel.service forwards it to 127.0.0.1:9876 here; this runs mcpo (pinned,
hash-locked) on 127.0.0.1:8790 as an OpenAPI server with a bearer API key.
The key is read from the systemd credential so it never appears in the process argv.
"""+'"""'+r"""
import os
import sys

with open(os.path.join(os.environ["CREDENTIALS_DIRECTORY"], "api_key")) as fh:
    key = fh.read().strip()
if len(key) < 32:
    sys.exit("burp-mcp-bridge: api_key credential missing or too short")

sys.argv = ["mcpo", "--host", "127.0.0.1", "--port", "8790",
            "--api-key", key, "--strict-auth",
            "--cors-allow-origins", "http://127.0.0.1:8790",
            "--type", "sse", "--name", "Burp Suite (WinDesk3)",
            "--description", "Burp Suite Pro MCP on WinDesk3 via ssh forward (OP #498)",
            "--", "http://127.0.0.1:9876/"]
from mcpo import app  # noqa: E402
app()
"""), ('3. /etc/systemd/system/burp-mcp-bridge.service  (root:root 0644)', r"""
[Unit]
Description=Burp MCP bridge for Open WebUI (mcpo, OP #498)
After=burp-mcp-tunnel.service
Wants=burp-mcp-tunnel.service

[Service]
User=burp-mcp
Group=burp-mcp
LoadCredential=api_key:/etc/burp-mcp/api_key
ExecStart=/opt/burp-mcp/venv/bin/python /opt/burp-mcp/run-mcpo.py
Restart=always
RestartSec=15
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
PrivateDevices=yes
ProtectKernelTunables=yes
ProtectControlGroups=yes
RestrictSUIDSGID=yes

[Install]
WantedBy=multi-user.target
"""), r"""
sudo systemctl daemon-reload
sudo systemctl enable --now burp-mcp-tunnel.service burp-mcp-bridge.service
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8790/openapi.json      # 401 without the key
"""],
     check='Both units active; <code>127.0.0.1:8790</code> listening; unauthenticated <code>/openapi.json</code> = <b>401</b> (also through the ingress, 12.1). Unit and script measured; <code>/etc/burp-mcp/api_key</code> is root 0600, 65 bytes.',
     nv=False,
     note='The comment block at the top of the live unit says "Bearer key: /etc/burp-mcp/api_key (root 0600), Vault creds/apps/burp-mcp field api_key"; it is left out above only to keep the listing short.')
step('53.4', 'Manual, not reproducible by script: Burp itself on WinDesk3',
     'Nothing listens on WinDesk3 :9876 unless Burp Suite Pro is running with the MCP server enabled in its MCP extension tab. This is a GUI step in a licensed desktop application.',
     [r"""
# On WinDesk3, as James: start Burp Suite Pro, open the MCP tab of the PortSwigger MCP Server extension,
# enable the server on 127.0.0.1:9876. Then on the MCP VM:
sudo systemctl restart burp-mcp-bridge
# check from the MCP VM:  ss -ltn | grep 9876                 -> the tunnel's local end (always there)
# check on WinDesk3:         netstat -ano | findstr :9876        -> must show LISTENING; empty = Burp/extension down
"""],
     check='On 2026-11-24 the WinDesk3 <code>netstat</code> showed <b>nothing on :9876</b> (Burp not running), so Burp tool calls fail today even though the tunnel and bridge are up and Open WebUI still lists the cached tools. That is the normal state while Burp is closed.',
     nv=False,
     note='Known failure (OP #779): unattended-upgrades restarted the tunnel/bridge (needrestart) and Burp\'s MCP server stopped listening while Burp kept running; the bridge then crash-loops with "Server disconnected without sending a response". Fix: re-enable the MCP server inside Burp, then restart the bridge. A needrestart exclusion for <code>burp-mcp-*</code> was proposed, not applied. PowerShell over SSH on WinDesk3 needs the full path <code>C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\powershell.exe</code>.')
end()

# ------------------------------------------------------------------ 54
section('s54', '54', 'MCP VM: Ghidra and JADX headless MCP servers',
        'Two reverse-engineering servers that share <code>/srv/reverse-engineering</code> (projects + uploaded samples). Both bind loopback; Ghidra has its own bearer, JADX has none (nginx adds one, 8.1).')
step('54.1', 'Java runtimes and the Ghidra distribution',
     'Ghidra 12.2 needs JDK 21+; the JADX jar targets Java 17+. Both JDKs are installed; <code>/usr/bin/java</code> resolves to 25 (the newest installed alternative), which both run on.',
     [r"""
sudo apt-get install -y openjdk-21-jdk openjdk-25-jdk-headless unzip
# Ghidra: official release zip (the one this host runs: build date 2026-Oct-16)
curl -fLO https://github.com/NationalSecurityAgency/ghidra/releases/download/Ghidra_12.2_build/ghidra_12.2_PUBLIC_20261016.zip
echo '2c2cd776db3c1f6a097ba418922378ac3649cadd5e844a6f5f088ae628a7be67  ghidra_12.2_PUBLIC_20261016.zip' | sha256sum -c -
sudo install -d -m 0755 /opt/reverse-engineering
sudo unzip -q ghidra_12.2_PUBLIC_*.zip -d /tmp/ghidra-unpack
sudo mv /tmp/ghidra-unpack/ghidra_12.2_PUBLIC /opt/reverse-engineering/ghidra
sudo chown -R labadmin:'domain users' /opt/reverse-engineering/ghidra
grep application.version /opt/reverse-engineering/ghidra/Ghidra/application.properties
"""],
     check='<code>application.version=12.2</code>; <code>java -version</code> = openjdk 25.0.5.1; <code>/usr/lib/jvm</code> has java-21 and java-25. Measured (packages openjdk-21-jdk 21.0.13.1, openjdk-25-jdk-headless 25.0.5.1).',
     nv=True,
     note='Tagged: the lab download itself was not recorded and the zip is no longer on the host; the installed tree reports <code>application.version=12.2</code>, build date <code>2026-Oct-16 1220 UTC</code>, which is the official <code>ghidra_12.2_PUBLIC_20261016.zip</code> (569,712,708 bytes; sha256 above = GitHub\'s asset digest for release <code>Ghidra_12.2_build</code>, checked 2026-11-24). No local saved copy: keep one in the off-host software store. The directory, version and owner are measured (<code>/opt/reverse-engineering/ghidra</code> owned by labadmin, dated 2026-10-16). <code>JAVA_HOME_OVERRIDE</code> in <code>support/launch.properties</code> is empty, so Ghidra picks the JDK itself; the user config dir is <code>/home/labadmin/.config/ghidra/ghidra_12.2_PUBLIC</code>.')
step('54.2', 'ghidra-headless-mcp (git clone + venv)',
     'A headless Ghidra MCP server (42 tools) that drives <code>analyzeHeadless</code>; no GUI, no bridge plugin. Upstream <code>requirements.txt</code> uses open ranges (<code>mcp&gt;=1.2,&lt;2</code>, <code>mcpo</code> unpinned), so install the frozen set below for a repeatable build.',
     [r"""
sudo git clone https://github.com/djandrei/ghidra-headless-mcp.git /opt/reverse-engineering/ghidra-mcp
sudo git -C /opt/reverse-engineering/ghidra-mcp checkout e3d71d68e8a05a1948bdec8d626c1fa2a2de4051
sudo python3 -m venv /opt/reverse-engineering/ghidra-mcp/.venv
cat > /tmp/ghmcp-freeze.txt <<'EOF'
annotated-doc==0.0.7
annotated-types==0.8.0
anyio==4.16.0
attrs==26.1.0
bcrypt==5.0.0
certifi==2026.10.23
cffi==2.1.1
click==8.5.1
cryptography==50.0.2
fastapi==0.165.0
h11==0.16.0
httpcore==1.0.9
httpx==0.28.1
httpx-sse==0.4.3
idna==3.20
jsonschema==4.26.0
jsonschema-specifications==2025.9.1
markdown-it-py==4.3.0
mcp==1.30.0
mcpo==0.0.20
mdurl==0.1.2
opentelemetry-api==1.45.2
packaging==26.3
passlib==1.7.4
pycparser==3.12
pydantic==2.14.3
pydantic-settings==2.16.3
pydantic_core==2.50.4
Pygments==2.21.0
PyJWT==2.15.1
python-dotenv==1.2.4
python-multipart==0.0.34
referencing==0.37.0
rich==15.0.0
rpds-py==2026.9.1
shellingham==1.5.4
sse-starlette==3.7.0
starlette==1.10.0
typer==0.29.2
typing-inspection==0.4.5
typing_extensions==4.16.0
uvicorn==0.54.0
watchdog==7.1.0
EOF
sudo /opt/reverse-engineering/ghidra-mcp/.venv/bin/pip install -r /tmp/ghmcp-freeze.txt
sudo chown -R claude_admin:claude_admin /opt/reverse-engineering/ghidra-mcp      # lab owner; the service only reads it
sudo install -d -o labadmin -g 'domain users' -m 0755 /srv/reverse-engineering /srv/reverse-engineering/projects /srv/reverse-engineering/samples
"""],
     check='<code>git -C /opt/reverse-engineering/ghidra-mcp log -1 --format=%H</code> = <code>e3d71d68…</code> ("gen_callgraph: number nodes in entry-address order"); <code>.venv/bin/pip freeze</code> matches the list (measured; pytest/pytest-cov/coverage are also in the lab venv and are not needed at runtime). <code>ghidra_headless_mcp.py</code> sha256 <code>376091b6…</code>.',
     nv=True,
     note='Tagged: the lab ran <code>pip install -r requirements.txt</code> on 2026-11-19 and the versions above are what that resolved to; installing from the freeze is the repeatable equivalent and was not itself run.')
step('54.3', 'Ghidra MCP settings and unit',
     'The bearer key is the one Open WebUI and the Claude/Codex seats send. The unit forces <code>--host 127.0.0.1</code>; the env file\'s <code>GHMCP_HTTP_HOST=0.0.0.0</code> is overridden by the command line and has no effect. The MCP SDK accepts only loopback Host headers, which is why the ingress rewrites Host (8.1).',
     [('/etc/reverse-engineering-ghmcp.env  (root:root 0600; key from Vault <code>creds/apps/claude-code/mcp/ghidra</code> #headers_json, the value after "Bearer ")', r"""
GHMCP_API_KEY=<GHMCP_API_KEY>
GHIDRA_INSTALL_DIR=/opt/reverse-engineering/ghidra
PROJECT_LOCATION=/srv/reverse-engineering/projects
UPLOAD_DIR=/srv/reverse-engineering/samples
GHMCP_HTTP_HOST=0.0.0.0
GHMCP_HTTP_PORT=1351
"""), ('/etc/systemd/system/ghidra-headless-mcp.service  (root:root 0644)', r"""
[Unit]
Description=Ghidra Headless MCP
After=network-online.target
Wants=network-online.target
[Service]
User=labadmin
Group=domain users
WorkingDirectory=/opt/reverse-engineering/ghidra-mcp
EnvironmentFile=/etc/reverse-engineering-ghmcp.env
ExecStart=/opt/reverse-engineering/ghidra-mcp/.venv/bin/python /opt/reverse-engineering/ghidra-mcp/ghidra_headless_mcp.py --http --host 127.0.0.1 --port 1351
Restart=on-failure
RestartSec=5
NoNewPrivileges=true
ProtectSystem=full
ReadWritePaths=/srv/reverse-engineering /home/labadmin/.config/ghidra
[Install]
WantedBy=multi-user.target
"""), r"""
sudo systemctl daemon-reload && sudo systemctl enable --now ghidra-headless-mcp
curl -s -o /dev/null -w '%{http_code}\n' -X POST -H 'Content-Type: application/json' -H 'Accept: application/json, text/event-stream' \
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-03-26","capabilities":{},"clientInfo":{"name":"chk","version":"0"}}}' \
  http://127.0.0.1:1351/mcp                    # 401 without the key
"""],
     check='Active, <code>127.0.0.1:1351</code>; unauthenticated initialize <b>401</b> (also via the ingress, 12.1). Unit and env file names measured; the key value was not read.',
     nv=False,
     note='Shortcut not taken: <code>GHMCP_ALLOWED_HOSTS</code> could whitelist the ingress name instead of the Host rewrite.')
step('54.4', 'JADX headless MCP (Java decompiler)',
     'One fat jar, run with a 20 GB heap. <b>It has no authentication of its own</b>: it must stay on loopback, and the ingress checks a bearer before proxying (8.1).',
     [r"""
sudo install -d -o claude_admin -g claude_admin -m 0755 /opt/reverse-engineering/jadx
# upstream release asset (renamed on install); saved copy + SHA256SUMS + PROVENANCE.md in Scripts/owui-ha/configs/ollama1/artifacts/jadx-headless-mcp/
curl -fL -o jadx-headless-mcp.jar https://github.com/Samael-Z/jadx-headless-mcp/releases/download/v1.4.0/jadx-headless-mcp-v2.jar
sudo install -m 0664 -o claude_admin -g claude_admin jadx-headless-mcp.jar /opt/reverse-engineering/jadx/jadx-headless-mcp.jar
sha256sum /opt/reverse-engineering/jadx/jadx-headless-mcp.jar   # must be 4ef9a3c0797250fa01e9275c5a531a70b2896e19f3a7b22701e48260af731977
sudo install -d -o labadmin -g 'domain users' -m 0755 /var/cache/jadx-mcp
""", ('/etc/systemd/system/jadx-headless-mcp.service  (root:root 0644)', r"""
[Unit]
Description=JADX Headless MCP for Java decompilation
After=network-online.target
Wants=network-online.target
[Service]
User=labadmin
Group=domain users
WorkingDirectory=/opt/reverse-engineering/jadx
Environment=JADX_CACHE_DIR=/var/cache/jadx-mcp
ExecStart=/usr/bin/java -Xmx20g -Djava.awt.headless=true -jar /opt/reverse-engineering/jadx/jadx-headless-mcp.jar --host 127.0.0.1 --port 8650
Restart=on-failure
RestartSec=5
NoNewPrivileges=true
ProtectSystem=full
ReadWritePaths=/var/cache/jadx-mcp /srv/reverse-engineering
[Install]
WantedBy=multi-user.target
"""), r"""
sudo systemctl daemon-reload && sudo systemctl enable --now jadx-headless-mcp
"""],
     check='Active, java listening <code>127.0.0.1:8650</code>; jar manifest <code>Main-Class: com.zin.jadxheadless.Main</code>, <code>META-INF/maven/com.zin.jadxheadless/jadx-headless-mcp-v2/pom.properties</code> = version <b>1.4.0</b>, built 2026-06-09, Java 17. Through the ingress: no key / bogus key 401, Vault bearer 200 (12.1). Measured.',
     nv=False,
     note='<b>Origin (pinned 2026-11-24, OP #1076):</b> GitHub <code>https://github.com/Samael-Z/jadx-headless-mcp</code>, release <b>v1.4.0</b> (2026-06-09, built by GitHub Actions; tag commit <code>9f7d5668</code>), asset <code>jadx-headless-mcp-v2.jar</code>, 71,084,739 bytes; GitHub\'s asset digest equals the sha256 above. It was fetched with <code>curl</code> on 2026-11-19 by a Codex session and renamed. MANIFEST.MF carries no Implementation-* entries; the Maven id is <code>com.zin.jadxheadless:jadx-headless-mcp-v2:1.4.0</code> (jadx 1.5.5, MCP SDK 1.1.3, Jetty 12.0.16). The upstream repo has <b>no licence file</b>: keep the copy internal. Saved copy: <code>C:\\Users\\labadmin\\Scripts\\owui-ha\\configs\\ollama1\\artifacts\\jadx-headless-mcp\\</code> (jar, <code>SHA256SUMS</code>, <code>PROVENANCE.md</code>); an off-host backup-share copy is still outstanding. If the release asset disappears, rebuild from that copy, never from a different version. With 20 GB heap plus Ollama and the other services, the 64 GB VM has no room for a second large JVM.')
end()

# ------------------------------------------------------------------ 55
section('s55', '55', 'MCP VM: Wazuh bridge and Veeam Backup & Replication MCP')
step('55.1', 'Wazuh API account and secrets',
     'The bridge logs in to the Wazuh manager API (wazuh-1, 10.1.0.160:55000) as a dedicated user and offers Wazuh tools over MCP and OpenAPI. It started read-only (user <code>openwebui-wazuh</code>, Wazuh role readonly); on 2026-11-22 (OP #1039, James\'s call) it was widened: the live config uses user <b><code>wazuh-mcp</code></b>, which holds Wazuh role <b>administrator</b> (granted through the dashboard\'s wazuh-wui API user), and the bridge gained generic <code>wazuh_api_get</code> / <code>wazuh_api_request</code> tools. <b>The unit description still says "Read-only"; it is not.</b>',
     [('/etc/wazuh-bridge/  (root:wazuh-bridge 0750)', r"""
sudo install -d -o root -g wazuh-bridge -m 0750 /etc/wazuh-bridge
# the manager's API certificate, pinned (self-signed CN=wazuh.com, expires 2027-11-15, sha256 fingerprint 36:8C:D2:7F:...:CD:22):
ssh -n claude_admin@10.1.0.160 'sudo cat /var/ossec/api/configuration/ssl/server.crt' | sudo install -m 0644 -o root -g root /dev/stdin /etc/wazuh-bridge/server.crt
"""), ('/etc/wazuh-bridge/config.json  (root:wazuh-bridge 0640) - written by a script from the secret manager, never typed', r"""
{"username": "wazuh-mcp", "password": "<WAZUH_MCP_PASSWORD>", "bridge_token": "<BRIDGE_TOKEN>", "codex_token": "<CODEX_TOKEN>"}
""")],
     check='<code>sudo python3 -c \'import json;print(sorted(json.load(open("/etc/wazuh-bridge/config.json"))))\'</code> = <code>[\'bridge_token\', \'codex_token\', \'password\', \'username\']</code>; username <code>wazuh-mcp</code>; <code>openssl x509 -in /etc/wazuh-bridge/server.crt -noout -subject -enddate</code> = <code>CN = wazuh.com</code>, notAfter Nov 15 2027. Measured.',
     nv=False,
     note='<b>Vault:</b> the live <code>config.json</code> is copied, values unchanged, to <code>creds/apps/openwebui/toolhost/wazuh-bridge</code> #username, #password, #codex_token, #bridge_token (2026-11-24, OP #1076; fill the four placeholders above from it). <code>creds/apps/wazuh/openwebui-readonly</code> is the <i>original</i> read-only user (its #bridge_token is the same value; its username/password are not the live ones) and was left untouched. The bearer Open WebUI sends is also in <code>creds/apps/claude-code/mcp/wazuh</code> #headers_json. Wazuh-side provisioning: <code>Scripts/wazuh-deploy/provision_wazuh_mcp.py</code> (role <code>wazuh-mcp-management</code> + readonly); the later role change to administrator was done by hand (memory <code>reference-claude-code-mcp-servers-1039</code>). The certificate pin is the API\'s own self-signed cert, so <code>check_hostname</code> is off in the bridge; re-copy it when wazuh-1 renews its API cert.')
step('55.2', 'Wazuh bridge code and unit',
     'Our own single-file server (Python stdlib only, so it uses the system <code>python3</code>): MCP on <code>/mcp</code> and OpenAPI on <code>/openapi.json</code>, bearer = <code>bridge_token</code> or <code>codex_token</code>. It refuses any request with an <code>Origin</code> header or an unexpected Host (only 127.0.0.1/localhost on 8765, 18765, 28765), which is why the ingress rewrites both (8.1).',
     [('/opt/open-webui/wazuh-bridge.py  (root:root 0644, sha256 2fd6c630199ad1e8a64d894caa6383bf921d9516c537447bc6df5cd6fd547c61) - exactly as deployed', r'''"""Authenticated Wazuh management tools over MCP HTTP and OpenAPI on loopback."""

import base64
import hmac
import json
import re
import ssl
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

CONFIG = json.loads(Path("/etc/wazuh-bridge/config.json").read_text())
ORIGIN = "https://10.1.0.160:55000"
TLS = ssl.create_default_context(cafile="/etc/wazuh-bridge/server.crt")
TLS.check_hostname = False  # The installed, pinned API certificate has CN=wazuh.com.
TOKEN = None
TOKEN_EXPIRY = 0
TOKEN_LOCK = threading.Lock()
MAX_BODY = 65536
MAX_RESPONSE = 4 * 1024 * 1024
PROTOCOLS = ("2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25")

LIMIT = {"type": "integer", "minimum": 1, "maximum": 100, "default": 50}
AGENT = {"type": "string", "pattern": "^[0-9]{3,8}$"}
GROUP = {"type": "string", "pattern": "^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$"}

# name: (HTTP method, bridge route, upstream route, description, inputs, required inputs)
TOOLS = {
    "wazuh_agent_status": ("GET", "/agents/status", "/agents/summary/status", "Count agents by connection status.", {}, ()),
    "wazuh_list_agents": ("GET", "/agents", "/agents", "List agents and their connection status.", {"limit": LIMIT}, ()),
    "wazuh_manager_info": ("GET", "/manager", "/manager/info", "Get Wazuh manager information.", {}, ()),
    "wazuh_manager_status": ("GET", "/manager/status", "/manager/status", "Get Wazuh manager daemon status.", {}, ()),
    "wazuh_manager_stats": ("GET", "/manager/stats", "/manager/stats", "Get Wazuh manager statistics.", {}, ()),
    "wazuh_list_groups": ("GET", "/groups", "/groups", "List Wazuh agent groups.", {"limit": LIMIT}, ()),
    "wazuh_list_rules": ("GET", "/rules", "/rules", "List Wazuh detection rules.", {"limit": LIMIT}, ()),
    "wazuh_list_decoders": ("GET", "/decoders", "/decoders", "List Wazuh decoders.", {"limit": LIMIT}, ()),
    "wazuh_cluster_status": ("GET", "/cluster/status", "/cluster/status", "Get Wazuh cluster status.", {}, ()),
    "wazuh_create_group": ("POST", "/groups", "/groups", "Create a Wazuh agent group.", {"group_id": GROUP}, ("group_id",)),
    "wazuh_assign_agent_group": ("PUT", "/agents/assign-group", "/agents/{agent_id}/group/{group_id}", "Add one agent to a group.", {"agent_id": AGENT, "group_id": GROUP}, ("agent_id", "group_id")),
    "wazuh_unassign_agent_group": ("PUT", "/agents/unassign-group", "/agents/{agent_id}/group/{group_id}", "Remove one agent from a group.", {"agent_id": AGENT, "group_id": GROUP}, ("agent_id", "group_id")),
    "wazuh_restart_agent": ("PUT", "/agents/restart", "/agents/{agent_id}/restart", "Restart one Wazuh agent.", {"agent_id": AGENT}, ("agent_id",)),
}
# Full Wazuh API access (OP #1039, James 2026-11-22): any manager API endpoint, bounded by the
# wazuh-mcp user's Wazuh RBAC role. Path must be an absolute API path; no scheme, host, '..' or control chars.
API_PATH = {"type": "string", "pattern": "^/[A-Za-z0-9_./,:=@*%+-]{0,300}$"}
API_QUERY = {"type": "object", "additionalProperties": {"type": ["string", "integer", "boolean"]}}
TOOLS["wazuh_api_get"] = ("GET", "/api/get", "", "Read any Wazuh manager API endpoint (GET). Example path: /agents, /syscollector/001/packages, /vulnerability/001.", {"path": API_PATH, "query": API_QUERY}, ("path",))
TOOLS["wazuh_api_request"] = ("POST", "/api/request", "", "Call any Wazuh manager API endpoint with GET, POST, PUT or DELETE and an optional JSON body. Writes change the Wazuh manager.", {"method": {"type": "string", "enum": ["GET", "POST", "PUT", "DELETE"]}, "path": API_PATH, "query": API_QUERY, "body": {"type": ["object", "array"]}}, ("method", "path"))
GENERIC = {"wazuh_api_get", "wazuh_api_request"}
ROUTES = {(method, route): name for name, (method, route, *_) in TOOLS.items()}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


UPSTREAM = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=TLS), NoRedirect())


def wazuh_token():
    global TOKEN, TOKEN_EXPIRY
    with TOKEN_LOCK:
        if TOKEN and time.monotonic() < TOKEN_EXPIRY:
            return TOKEN
        credentials = f"{CONFIG['username']}:{CONFIG['password']}".encode()
        request = urllib.request.Request(
            ORIGIN + "/security/user/authenticate?raw=true", data=b"",
            headers={"Authorization": "Basic " + base64.b64encode(credentials).decode()},
        )
        with UPSTREAM.open(request, timeout=15) as response:
            TOKEN = response.read(32768).decode().strip()
        TOKEN_EXPIRY = time.monotonic() + 600
        return TOKEN


def tool_schema(name):
    method, _, _, description, properties, required = TOOLS[name]
    return {
        "name": name, "description": description,
        "inputSchema": {"type": "object", "properties": properties, "required": list(required), "additionalProperties": False},
        "annotations": {"readOnlyHint": method == "GET"},
    }


def openapi():
    paths = {}
    for name, (method, route, _, description, properties, required) in TOOLS.items():
        operation = {"operationId": name, "summary": description, "responses": {"200": {"description": "Wazuh result"}}}
        if method == "GET" and properties:
            operation["parameters"] = [
                {"name": field, "in": "query", "required": field in required, "schema": spec}
                for field, spec in properties.items() if spec.get("type") != "object"
            ]
        if method != "GET":
            operation["requestBody"] = {"required": True, "content": {"application/json": {"schema": tool_schema(name)["inputSchema"]}}}
        paths.setdefault(route, {})[method.lower()] = operation
    return {
        "openapi": "3.0.3",
        "info": {"title": "Wazuh DevNet management", "version": "2.0.0"},
        "paths": paths,
        "components": {"securitySchemes": {"bridgeBearer": {"type": "http", "scheme": "bearer"}}},
        "security": [{"bridgeBearer": []}],
    }


def execute(name, arguments):
    global TOKEN
    if not isinstance(name, str) or name not in TOOLS or not isinstance(arguments, dict):
        raise ValueError("Expected a known tool and an arguments object.")
    method, _, path, _, properties, required = TOOLS[name]
    if set(arguments) - set(properties) or set(required) - set(arguments):
        raise ValueError("Unexpected or missing tool arguments.")
    if name in GENERIC:
        method = arguments.get("method", "GET") if name == "wazuh_api_request" else "GET"
        if method not in ("GET", "POST", "PUT", "DELETE"):
            raise ValueError("Invalid method.")
        path = arguments["path"]
        if not isinstance(path, str) or not re.fullmatch(API_PATH["pattern"], path) or ".." in path or path.startswith("//"):
            raise ValueError("Invalid path.")
        query = arguments.get("query") or {}
        if not isinstance(query, dict) or any(not isinstance(v, (str, int, bool)) for v in query.values()):
            raise ValueError("Invalid query.")
        if query:
            path += "?" + urlencode({k: (str(v).lower() if isinstance(v, bool) else v) for k, v in query.items()})
        body = arguments.get("body")
        if body is not None and (name != "wazuh_api_request" or not isinstance(body, (dict, list))):
            raise ValueError("Invalid body.")
        data = json.dumps(body).encode() if body is not None else None
        if data is not None and len(data) > MAX_BODY:
            raise ValueError("Body too large.")
        return upstream(method, path, data)
    for field, value in arguments.items():
        spec = properties[field]
        if spec["type"] == "integer":
            valid = type(value) is int and spec["minimum"] <= value <= spec["maximum"]
        else:
            valid = isinstance(value, str) and re.fullmatch(spec["pattern"], value)
        if not valid:
            raise ValueError(f"Invalid {field}.")
    if name == "wazuh_unassign_agent_group":
        if arguments["group_id"] == "default":
            raise ValueError("The default group cannot be removed with this tool.")
        method = "DELETE"
    path = path.format(**arguments)
    if "limit" in properties:
        query = {"limit": arguments.get("limit", 50)}
        if name == "wazuh_list_agents":
            query["select"] = "id,name,status,ip,os.name,lastKeepAlive"
        path += "?" + urlencode(query)
    body = json.dumps({"group_id": arguments["group_id"]}).encode() if name == "wazuh_create_group" else None
    return upstream(method, path, body)


def upstream(method, path, body):
    global TOKEN
    token = wazuh_token()
    request = urllib.request.Request(
        ORIGIN + path, data=body, method=method,
        headers={"Authorization": "Bearer " + token, "Content-Type": "application/json", "Accept": "application/json"},
    )
    try:
        with UPSTREAM.open(request, timeout=25) as response:
            data = response.read(MAX_RESPONSE + 1)
    except urllib.error.HTTPError as exc:
        if exc.code == 401:
            with TOKEN_LOCK:
                if TOKEN == token:
                    TOKEN = None
        raise
    if len(data) > MAX_RESPONSE:
        raise OSError("Wazuh response exceeds the size limit.")
    return json.loads(data)


def rpc_error(ident, code, message):
    return {"jsonrpc": "2.0", "id": ident, "error": {"code": code, "message": message}}


def mcp(message):
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
        return rpc_error(None, -32600, "Invalid request.")
    if "id" not in message:
        return None
    ident = message["id"]
    method = message.get("method")
    params = message.get("params", {})
    if not isinstance(params, dict):
        return rpc_error(ident, -32602, "Expected an arguments object.")
    if method == "initialize":
        requested = params.get("protocolVersion")
        result = {
            "protocolVersion": requested if requested in PROTOCOLS else "2025-06-18",
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "wazuh-devnet", "version": "2.0.0"},
        }
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": [tool_schema(name) for name in TOOLS]}
    elif method == "tools/call":
        try:
            data = execute(params.get("name"), params.get("arguments", {}))
            error = bool(data.get("error") or (data.get("data") or {}).get("total_failed_items"))
            result = {"content": [{"type": "text", "text": json.dumps(data)}], "isError": error}
        except ValueError as exc:
            return rpc_error(ident, -32602, str(exc))
        except urllib.error.HTTPError as exc:
            result = {"content": [{"type": "text", "text": f"Wazuh returned HTTP {exc.code}."}], "isError": True}
        except OSError:
            result = {"content": [{"type": "text", "text": "Wazuh API unavailable."}], "isError": True}
    else:
        return rpc_error(ident, -32601, "Method not found.")
    return {"jsonrpc": "2.0", "id": ident, "result": result}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def respond(self, status, value=None):
        data = json.dumps(value, separators=(",", ":")).encode() if value is not None else b""
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        if status == 401:
            self.send_header("WWW-Authenticate", "Bearer")
        self.end_headers()
        if data:
            self.wfile.write(data)

    def read_json(self):
        size = int(self.headers.get("Content-Length", "0"))
        if not 0 < size <= MAX_BODY:
            raise ValueError("Missing or oversized request body.")
        return json.loads(self.rfile.read(size))

    def handle_request(self):
        url = urlsplit(self.path)
        if self.headers.get("Origin") or self.headers.get("Host") not in {"127.0.0.1:8765", "localhost:8765", "127.0.0.1:18765", "127.0.0.1:28765", "localhost:28765"}:
            return self.respond(403, {"error": "unexpected origin or host"})
        if self.command == "GET" and url.path == "/openapi.json":
            return self.respond(200, openapi())
        auth = self.headers.get("Authorization", "").encode()
        if not any(hmac.compare_digest(auth, ("Bearer " + token).encode()) for token in (CONFIG["bridge_token"], CONFIG["codex_token"])):
            return self.respond(401, {"error": "unauthorized"})
        if url.path == "/mcp":
            if self.command != "POST":
                return self.respond(405)
            try:
                result = mcp(self.read_json())
            except (ValueError, UnicodeError):
                result = rpc_error(None, -32700, "Invalid JSON body.")
            return self.respond(202 if result is None else 200, result)
        name = ROUTES.get((self.command, url.path))
        if not name:
            return self.respond(404, {"error": "not found"})
        try:
            if self.command == "GET":
                query = parse_qs(url.query, keep_blank_values=True)
                if name == "wazuh_api_get":
                    if any(len(values) != 1 for values in query.values()) or "path" not in query:
                        raise ValueError("Invalid query parameters.")
                    path = query.pop("path")[0]
                    arguments = {"path": path, "query": {key: values[0] for key, values in query.items()}}
                else:
                    if set(query) - {"limit"} or any(len(values) != 1 for values in query.values()):
                        raise ValueError("Invalid query parameters.")
                    arguments = {key: int(values[0]) for key, values in query.items()}
            else:
                arguments = self.read_json()
            return self.respond(200, execute(name, arguments))
        except ValueError as exc:
            return self.respond(400, {"error": str(exc)})
        except urllib.error.HTTPError as exc:
            return self.respond(exc.code, {"error": f"Wazuh returned HTTP {exc.code}."})
        except OSError:
            return self.respond(502, {"error": "Wazuh API unavailable."})

    do_GET = do_POST = do_PUT = do_DELETE = handle_request


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", 8765), Handler).serve_forever()'''),
      ('/etc/systemd/system/openwebui-wazuh-bridge.service  (root:root 0644)', r"""
[Unit]
Description=Wazuh DevNet management OpenAPI/MCP tool server (read + write, wazuh-mcp = Wazuh administrator, OP #1039)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=wazuh-bridge
Group=wazuh-bridge
ExecStart=/usr/bin/python3 /opt/open-webui/wazuh-bridge.py
Restart=on-failure
RestartSec=5
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true
RestrictAddressFamilies=AF_INET AF_UNIX
CapabilityBoundingSet=

[Install]
WantedBy=multi-user.target
"""), r"""
sudo install -d -m 0755 /opt/open-webui
sudo install -m 0644 wazuh-bridge.py /opt/open-webui/wazuh-bridge.py
sudo systemctl daemon-reload && sudo systemctl enable --now openwebui-wazuh-bridge
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8765/openapi.json      # 200: the spec is public on loopback; tool calls need the bearer
"""],
     check='Active, <code>127.0.0.1:8765</code>; <code>/openapi.json</code> 200 locally and through the ingress (12.1); 15 tools listed by Open WebUI (12.3). Code and unit measured.',
     nv=False,
     note='Repo copies in <code>Scripts/wazuh-deploy/</code> (<code>openwebui_wazuh_bridge.py</code>, <code>wazuh_management_bridge.py</code>) are <b>older</b> than the live file (different sha256); the listing above is the live one. <code>deploy_openwebui_wazuh_bridge.py</code> is the original installer (creates the user and /etc/wazuh-bridge as above). Another seat (codex_token, port 18765 tunnel) also uses this bridge. The bridge is <b>not read-only</b>: <code>wazuh-mcp</code> has the Wazuh role administrator on purpose (OP #1039, the write path for Claude Code) and 5 of the 15 tools change Wazuh (create/assign/unassign group, restart agent, api_request); the unit Description said "Read-only" until OP #1076 relabelled it (2026-11-24, unit backup <code>.pre-1076</code>); the code\'s own metadata already says "Wazuh DevNet management".')
step('55.3', 'Veeam VBR MCP: build the image from source',
     'Veeam\'s official <code>vbr-mcp</code> server (Python 3.13, uv) has no published image; it is built locally from a pinned commit with its own <code>uv.lock</code>, using our Dockerfile (uv pinned to 0.12.18, slim base, non-root uid 10001).',
     [r"""
sudo install -d -m 0700 /opt/veeam-mcp
sudo git clone https://github.com/veeam-ai/veeam-mcp-server.git /opt/veeam-mcp/source
sudo git -C /opt/veeam-mcp/source checkout deac916954d4e2610362b53bd1111d2adc10f0f0
sudo chmod -R go-rwx /opt/veeam-mcp/source
# /opt/veeam-mcp/Dockerfile (root 0600) as listed below; build context = the project root servers/vbr-mcp
sudo docker build -t local/veeam-vbr-mcp:deac916 -f /opt/veeam-mcp/Dockerfile /opt/veeam-mcp/source/servers/vbr-mcp
""", ('/opt/veeam-mcp/Dockerfile  (root:root 0600)', r"""
# BUILD CONTEXT MUST BE THE PROJECT ROOT (servers/vbr-mcp)

ARG PYTHON_VERSION=3.13

# Slim rather than the full -bookworm image: every dependency here is pure Python or ships a
# manylinux wheel, so the 800MB of build toolchain and git/mercurial in the full image is dead
# weight. Revisit if a dependency ever needs to compile from source.
ARG BASE_IMAGE="python:${PYTHON_VERSION}-slim-bookworm"

# Step 1. Build
FROM ${BASE_IMAGE} AS builder

# Pinned rather than :latest so the same commit always builds the same image.
COPY --from=ghcr.io/astral-sh/uv:0.12.18 /uv /uvx /bin/

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

WORKDIR /app

# Dependencies first, so the layer survives every source-only change.
# README.md comes along because pyproject.toml references it as the project readme.
COPY pyproject.toml uv.lock README.md LICENSE ./

RUN \
    uv sync --frozen --no-install-project --no-dev

COPY src ./src/
RUN uv sync --frozen --no-dev --no-editable

# Step 2. Deploy
FROM ${BASE_IMAGE} AS runtime

LABEL org.opencontainers.image.title="vbr-mcp" \
      org.opencontainers.image.description="MCP server exposing the Veeam Backup & Replication REST API to MCP clients" \
      org.opencontainers.image.source="https://github.com/veeam-ai/veeam-mcp-server" \
      org.opencontainers.image.licenses="MIT"

RUN adduser --disabled-password --gecos '' -u 10001 vbrmcp

WORKDIR /app

# The server talks MCP over stdio, the same as a local run: the MCP client starts the container
# itself with `docker run -i`. VBR_* credentials are injected at runtime, never baked into a layer.
ENV VIRTUAL_ENV=/app/.venv \
    PATH="/app/.venv/bin:$PATH"

# --no-editable installed the package into the venv, so the venv is the whole payload.
COPY --from=builder ${VIRTUAL_ENV} ${VIRTUAL_ENV}

USER 10001

CMD ["vbr-mcp"]
""")],
     check='<code>sudo docker images --digests local/veeam-vbr-mcp</code>: tag <code>deac916</code>, lab image id <code>sha256:4a6184706b2aca7b029a2f1c79357db4f04e6feb020cf431a2790f0c5fbed6c3</code> (built 2026-11-23 from base <code>python:3.13-slim-bookworm</code>, Python 3.13.18). A rebuild will get a different image id when the base tag has moved; that is expected.',
     nv=True,
     note='Tagged: the build command is reconstructed from the Dockerfile header and the image tag (the Dockerfile and source commit are measured). <b>Pin level:</b> source commit and uv.lock pinned; base image by tag only (to pin it, add <code>@sha256:a5a7017efc5969e00ae2b91c8eb0631049a569652aa4ffc4501769049ae45c72</code>, the base digest present on the host).')
step('55.4', 'Veeam VBR MCP: secrets, wrapper and container',
     'The service account <code>BUNKER\\svc-veeam-mcp</code> is a local account on the Bunker VBR server with the VBR role Backup Administrator (all 49 upstream tools, including restores and stopping jobs; Open WebUI exposes them to administrators only). TLS to Bunker is verified against int-EXAMPLE-CA. The wrapper turns the stdio server into HTTP on loopback :8794.',
     [('1. /etc/veeam-mcp/  (root 0700)', r"""
sudo install -d -m 0700 /etc/veeam-mcp
sudo install -m 0444 /usr/local/share/ca-certificates/clrootca.crt /etc/veeam-mcp/ca.pem      # int-EXAMPLE-CA root, expires 2030-10-21
"""), ('2. /etc/veeam-mcp/runtime.env  (root:root 0600; values from Vault <code>creds/platform/veeam/bunker-mcp</code> #username #password #mcp_bearer)', r"""
VBR_BASE_URL=https://bunker.int.example.internal
VBR_USERNAME=BUNKER\svc-veeam-mcp
VBR_PASSWORD=<VBR_PASSWORD>
VBR_VERIFY_TLS=true
VBR_API_VERSION=1.3-rev2
SSL_CERT_FILE=/etc/veeam-mcp/ca.pem
MCP_ENABLED=true
MCP_TOKENS=<MCP_BEARER>
"""), ('3. /etc/veeam-mcp/serve.py  (root:root 0444) - full tool set on 127.0.0.1:8794 (vbr_mcp.HTTP_HOST defaults to 127.0.0.1)', r"""
import vbr_mcp

vbr_mcp.TRANSPORT = "http"
vbr_mcp.HTTP_PORT = 8794
vbr_mcp.main()
"""), ('4. create the container once (restart unless-stopped; step 5 puts it under systemd)', r"""
sudo docker run -d --name veeam-vbr-mcp --restart unless-stopped --network host \
  --read-only --tmpfs /tmp:rw,noexec,nosuid,size=64m --cap-drop ALL --security-opt no-new-privileges \
  --env-file /etc/veeam-mcp/runtime.env \
  -v /etc/veeam-mcp/ca.pem:/etc/veeam-mcp/ca.pem:ro -v /etc/veeam-mcp/serve.py:/etc/veeam-mcp/serve.py:ro \
  local/veeam-vbr-mcp:deac916 /app/.venv/bin/python /etc/veeam-mcp/serve.py
"""), ('5. /etc/systemd/system/veeam-vbr-mcp.service  (root:root 0644; added 2026-11-24, OP #1076)', r"""
[Unit]
Description=Veeam VBR MCP server (container veeam-vbr-mcp, 127.0.0.1:8794, OP #1036/#1076)
Documentation=https://openproject.int.example.internal/work_packages/1076
Requires=docker.service
After=docker.service network-online.target
Wants=network-online.target

[Service]
# The container is created once by the docker run in guide step 55.4 (restart unless-stopped);
# this unit starts and stops that same container so it is ordered after docker and visible in systemctl.
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/bin/docker start veeam-vbr-mcp
ExecStop=/usr/bin/docker stop -t 10 veeam-vbr-mcp

[Install]
WantedBy=multi-user.target
"""), r"""
sudo systemctl daemon-reload
sudo systemctl enable --now veeam-vbr-mcp.service
sudo systemctl restart veeam-vbr-mcp.service && sleep 4 && ss -ltn | grep 127.0.0.1:8794
"""],
     check='<code>sudo docker inspect veeam-vbr-mcp</code>: User 10001, Net host, ReadonlyRootfs true, CapDrop [ALL], SecurityOpt [no-new-privileges], Restart unless-stopped, Tmpfs <code>/tmp rw,noexec,nosuid,size=64m</code>, the two ro binds, Cmd <code>/app/.venv/bin/python /etc/veeam-mcp/serve.py</code>, env names exactly as the file above; <code>ss -ltn</code> shows <code>127.0.0.1:8794</code>; unauthenticated initialize through the ingress <b>401</b> (12.1). All measured; the <code>docker run</code> line is rebuilt from that inspect output. After step 5 (2026-11-24): <code>systemctl show veeam-vbr-mcp</code> = active/exited, enabled; a <code>systemctl restart</code> brought 8794 back within 4 s and the unauthenticated initialize from owui-a still returned 401.',
     nv=False,
     note='<code>/etc/veeam-mcp/serve-readonly.py</code> (root 0600) is an alternative wrapper that registers only <code>list_jobs, list_sessions, list_backups, list_repositories</code> and refuses any tool without <code>readOnlyHint</code>; it is <b>not</b> the one in use (James approved the full set, OP #1036). The unit (step 5) wraps the existing container instead of running <code>docker run</code> itself, so the run options stay exactly as created in step 4; to change an option, <code>docker rm -f</code> the container, re-run step 4, then <code>systemctl restart veeam-vbr-mcp</code>. <code>/etc/veeam-mcp/openwebui-before*.json</code> are leftover backups of Open WebUI config (root 0600) and can be deleted.')
end()

# ------------------------------------------------------------------ 56
section('s56', '56', 'MCP VM: Kali Linux MCP bridge (OP #1053)',
        'mcpo on 127.0.0.1:8791 runs the official Kali MCP stdio client over SSH on kali-1, as a forced command (57.2). Open WebUI sees an OpenAPI server at <code>/kali/</code>, admin-only. The ingress gives <code>/kali/</code> a 330 s timeout because scans are slow.')
step('56.1', 'Venv, keys and files on the MCP VM',
     'Same hash-locked mcpo as Burp. The SSH key and the API key arrive as systemd credentials. <code>/etc/kali-mcp</code> must be <b>0711</b>: the service user has to read <code>known_hosts</code>; at 0700 every call fails with "Host key verification failed".',
     [r"""
sudo install -d -m 0755 /opt/kali-mcp
sudo install -m 0644 /opt/burp-mcp/requirements.lock /opt/kali-mcp/requirements.lock      # identical file (53.1)
sudo python3 -m venv /opt/kali-mcp/venv
sudo /opt/kali-mcp/venv/bin/pip install --no-deps --require-hashes -r /opt/kali-mcp/requirements.lock
sudo install -d -m 0711 -o root -g root /etc/kali-mcp
sudo ssh-keygen -t ed25519 -N '' -C 'kali-mcp-bridge@ollama-1 (OP 1053)' -f /etc/kali-mcp/ssh_key     # ssh_key 0600, ssh_key.pub 0644
ssh-keyscan -t ed25519 10.1.0.23 | sudo tee /etc/kali-mcp/known_hosts >/dev/null                # compare with kali-1's host key out of band
sudo chmod 0644 /etc/kali-mcp/known_hosts
# API key (Open WebUI sends it as the bearer): from Vault creds/apps/claude-code/mcp/kali #headers_json, via stdin:
#   ... | sudo install -m 0600 -o root -g root /dev/stdin /etc/kali-mcp/api_key
"""],
     check='<code>ls -la /etc/kali-mcp</code>: dir <code>drwx--x--x root root</code>; <code>api_key</code> 0600 (63 bytes), <code>known_hosts</code> 0644 (one ed25519 line for 10.1.0.23), <code>ssh_key</code> 0600, <code>ssh_key.pub</code> 0644 with comment <code>kali-mcp-bridge@ollama-1 (OP 1053)</code>; <code>cmp /opt/kali-mcp/requirements.lock /opt/burp-mcp/requirements.lock</code> silent. Measured.',
     nv=True,
     note='Tagged because the key-generation and venv commands were not recorded (the resulting files are measured). <b>Vault:</b> the live pair is in <code>creds/apps/openwebui/toolhost/kali-bridge-ssh</code> #private_key, #public_key (copied unchanged 2026-11-24, OP #1076). To rebuild with the <b>same</b> key instead of <code>ssh-keygen</code>: <code>vault kv get -field=private_key creds/apps/openwebui/toolhost/kali-bridge-ssh | sudo install -m 0600 -o root -g root /dev/stdin /etc/kali-mcp/ssh_key</code> and the same for #public_key into <code>ssh_key.pub</code> (0644); then kali-1\'s authorized_keys (57.2) needs no change. Generating a new pair instead means replacing the ollama-1 line there.')
step('56.2', 'Wrapper script and unit',
     'mcpo spawns <code>ssh mcp@kali-1</code> per session; kali-1 ignores the command and runs its bridge (57.2).',
     [('/opt/kali-mcp/run-mcpo.py  (root:root 0755, sha256 33f45f41…)', r"""
#!/opt/kali-mcp/venv/bin/python
"""+'"""'+r"""Kali Linux MCP bridge for Open WebUI (OpenProject #1053).

kali-1 (.202.23) runs the official mcp-kali-server API on its own loopback. This runs mcpo
(pinned, hash-locked) on 127.0.0.1:8791 as an OpenAPI server with a bearer API key; mcpo spawns
the official stdio bridge over SSH to the forced-command account mcp@kali-1.
Key and API key arrive as systemd credentials so neither appears in argv.
"""+'"""'+r"""
import os
import sys

cred = os.environ["CREDENTIALS_DIRECTORY"]
with open(os.path.join(cred, "api_key")) as fh:
    key = fh.read().strip()
if len(key) < 32:
    sys.exit("kali-mcp-bridge: api_key credential missing or too short")

sys.argv = ["mcpo", "--host", "127.0.0.1", "--port", "8791",
            "--api-key", key, "--strict-auth",
            "--cors-allow-origins", "http://127.0.0.1:8791",
            "--name", "Kali Linux (kali-1)",
            "--description", "Official mcp-kali-server on kali-1 via SSH forced command (OP #1053)",
            "--", "ssh", "-i", os.path.join(cred, "ssh_key"),
            "-o", "BatchMode=yes", "-o", "IdentitiesOnly=yes", "-o", "StrictHostKeyChecking=yes",
            "-o", "UserKnownHostsFile=/etc/kali-mcp/known_hosts", "-o", "ServerAliveInterval=30",
            "mcp@10.1.0.23"]
from mcpo import app  # noqa: E402
app()
"""), ('/etc/systemd/system/kali-mcp-bridge.service  (root:root 0644)', r"""
[Unit]
Description=Kali Linux MCP bridge for Open WebUI (mcpo -> ssh mcp@kali-1, OP #1053)
After=network-online.target
Wants=network-online.target

[Service]
User=kali-mcp-bridge
Group=kali-mcp-bridge
LoadCredential=api_key:/etc/kali-mcp/api_key
LoadCredential=ssh_key:/etc/kali-mcp/ssh_key
ExecStart=/opt/kali-mcp/venv/bin/python /opt/kali-mcp/run-mcpo.py
Restart=always
RestartSec=15
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
PrivateDevices=yes
ProtectKernelTunables=yes
ProtectControlGroups=yes
RestrictSUIDSGID=yes

[Install]
WantedBy=multi-user.target
"""), r"""
sudo systemctl daemon-reload && sudo systemctl enable --now kali-mcp-bridge
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8791/openapi.json      # 401 without the key
"""],
     check='Active, <code>127.0.0.1:8791</code>; through the ingress <code>/kali/openapi.json</code> without a key <b>401</b> (12.1). Script and unit measured.',
     nv=False,
     note='Open WebUI row: <code>info.id=kali</code>, type openapi, <code>access_grants: []</code> = admin-only. Metasploit runs through this tool must be serial (memory <code>feedback-kali-mcp-metasploit-runs-must-be-serial</code>).')
end()

# ------------------------------------------------------------------ 57
section('s57', '57', 'kali-1 (10.1.0.23): prerequisites for the Kali tool',
        'kali-1 is part of the tool chain: without it <code>/kali/</code> answers but every tool call fails. Kali 2026.3 VMware image (now kali-rolling, kali-linux-headless 2026.4.2), 4 vCPU / 8 GB / 80 GB, folder Security. <b>Standalone accounts, not AD</b> (a winbind join hung every login and was backed out); no Salt (the baseline does not support Kali).')
step('57.1', 'VM and local accounts',
     'The official Workstation image ships a two-gigabyte-extent sparse disk that ESXi cannot run. vCenter\'s VirtualDiskManager.CopyVirtualDisk (thin) converts it in place, so ESXi shell access is not needed.',
     [r"""
# convert the uploaded disk (pyVmomi; lab helper convert_disk.py): CopyVirtualDisk(sourceName=<uploaded .vmdk>, destName=[vsanDatastore] kali-1-src/kali-1.vmdk, destSpec thin)
# first boot: rotate the stock kali:kali password at once -> Vault creds/infra-accounts/local/kali-1-kali (#username #password)
sudo useradd -m -s /bin/bash claude_admin ; sudo useradd -m -s /bin/bash codex_admin     # keys only, NOPASSWD sudo (fleet standard)
# /etc/ssh/sshd_config.d/60-agent-keys-only.conf
#   Match User claude_admin,codex_admin
#       PasswordAuthentication no
#       KbdInteractiveAuthentication no
# chrony -> DC1/DC2; rsyslog -> Graylog 10.1.0.12:5555/udp (+ Aria .11:514/tcp while Aria is off: pending)
"""],
     check='<code>ssh -i ~/.ssh/claude_admin claude_admin@10.1.0.23</code> works with the key; <code>/etc/ssh/sshd_config.d/60-agent-keys-only.conf</code> present (measured).',
     nv=True,
     note='Built 2026-11-23 under OP #1053 (memory <code>reference-kali-1-mcp-1053</code>); the commands here are a summary of that build, not a recorded transcript. When VMware Tools guest operations need the kali password, pass it as <code>GOVC_GUEST_LOGIN</code> in the environment, never in argv.')
step('57.2', 'mcp-kali-server and the forced-command account',
     'The Kali package provides two parts: <code>kali-server-mcp</code> (an HTTP API that runs the tools, as user <code>_mcp-kali</code>, on 127.0.0.1:5000) and <code>mcp-server</code> (the stdio MCP client that talks to that API). Remote MCP clients log in as <code>mcp</code>; sshd ignores whatever they ask to run and starts the stdio client. A smuggled command still gets the bridge.',
     [r"""
sudo apt-get update && sudo apt-get install -y mcp-kali-server        # lab: 0.0~git20260317.00154c0-0kali3 (kali-rolling, floats)
cat /etc/default/kali-server-mcp                                       # IP="127.0.0.1"  PORT="5000"  ARGS=""   (package default, unchanged)
sudo systemctl enable --now kali-server-mcp                            # vendor unit: User=_mcp-kali, ProtectSystem=full, PrivateTmp, ...
# do NOT enable mcp-server.service (lab: disabled); the stdio client is started per SSH session instead
sudo useradd -m -s /bin/bash -c 'Kali MCP stdio bridge (forced command, OP 1053)' mcp
sudo passwd -l mcp
sudo install -d -o mcp -g mcp -m 0700 /home/mcp/.ssh
""", ('/home/mcp/.ssh/authorized_keys  (mcp:mcp 0600) - one line per client; the command is forced by the key', r"""
from="<CLAUDE_CODE_HOST_IP>,10.9.0.0/24",restrict,command="/usr/bin/mcp-server --server http://127.0.0.1:5000" ssh-ed25519 <CLAUDE_ADMIN_PUBLIC_KEY> claude-automation
from="<CODEX_HOST_IP>,10.9.0.0/24",restrict,command="/usr/bin/mcp-server --server http://127.0.0.1:5000" ssh-ed25519 <CODEX_ADMIN_PUBLIC_KEY> codex-automation
from="<OLLAMA1_IP>",restrict,command="/usr/bin/mcp-server --server http://127.0.0.1:5000" ssh-ed25519 <OLLAMA1_BRIDGE_PUBLIC_KEY> kali-mcp-bridge@ollama-1 (OP 1053)
from="10.1.2.0/24,10.1.3.0/24,10.9.0.0/24",restrict,command="/usr/bin/mcp-server --server http://127.0.0.1:5000" ssh-ed25519 <MACMINI_PUBLIC_KEY> kali-mcp@macmini (OP 1056)
from="10.1.2.0/24,10.1.3.0/24,10.9.0.0/24",restrict,command="/usr/bin/mcp-server --server http://127.0.0.1:5000" ssh-ed25519 <MACBOOKPRO_PUBLIC_KEY> kali-mcp@macbookpro (OP 1056)
"""), ('/etc/ssh/sshd_config.d/61-kali-mcp-bridge.conf  (root:root 0644)', r"""
Match User mcp
    PasswordAuthentication no
    KbdInteractiveAuthentication no
    AllowTcpForwarding no
    X11Forwarding no
    PermitTTY no
"""), r"""
sudo sshd -t && sudo systemctl reload ssh
"""],
     check='Measured 2026-11-24: <code>kali-server-mcp</code> enabled + active, <code>ss -ltn</code> shows <code>127.0.0.1:5000</code> only (plus 22); <code>mcp-server</code> disabled; <code>passwd -S mcp</code> = <code>L</code> (locked); authorized_keys has the 5 lines above (keys elided); the sshd drop-in as listed. <code>/usr/bin/mcp-server</code> runs <code>python3 /usr/share/mcp-kali-server/client.py "$@"</code> (<code>/etc/default/mcp-server</code>: TIMEOUT 300).',
     nv=False,
     note='Every line carries <code>from=</code> (OP #1076). Lab values: <code>&lt;OLLAMA1_IP&gt;</code> = 10.1.0.44; <code>&lt;CLAUDE_CODE_HOST_IP&gt;</code> and <code>&lt;CODEX_HOST_IP&gt;</code> = 10.1.2.198 (both clients run on the same Windows workstation; sshd logs showed only that source for those keys), plus the VPN pool. Edit the file atomically: write a temp file in <code>/home/mcp/.ssh</code>, <code>chown mcp:mcp</code>, <code>chmod 0600</code>, then <code>mv</code>. A key used from an address outside its list is refused at login. The host firewall is 57.3. The API server has no sudo, so root-only scans (<code>nmap -sS</code>, <code>-O</code>) fail; granting sudo to <code>_mcp-kali</code> is James\'s call. The Mac (OP #1056), Claude Code and Codex clients use the same account with their own keys.')
step('57.3', 'Host firewall: nftables, SSH from admin networks only (OP #1076)',
     'Inbound is dropped by default. Allowed: established/related, loopback, ICMP/ICMPv6, and tcp/22 from DevNet, the home LAN, home Wi-Fi and the VPN pool, which covers every <code>from=</code> in 57.2. Outbound is open: this is a pentest box. Only sshd listens on the network (<code>ss -ltnup</code>: 22, plus 127.0.0.1:5000 for the API), so nothing else needs a rule.',
     [r"""
sudo ss -ltnup                                  # confirm nothing but sshd listens on a non-loopback address
sudo cp -p /etc/nftables.conf /etc/nftables.conf.pre-1076
sudo nft -c -f /tmp/nftables.conf               # syntax check the new file first
# safety net: flush the ruleset by itself in 3 minutes unless cancelled
sudo systemd-run --unit=nft-rollback --on-active=180 /usr/sbin/nft flush ruleset
sudo install -m 0755 -o root -g root /tmp/nftables.conf /etc/nftables.conf
sudo nft -f /etc/nftables.conf
""", ('/etc/nftables.conf  (root:root 0755)', r"""
#!/usr/sbin/nft -f
# kali-1 host firewall (OP #1076). Inbound: SSH from admin networks only. Outbound: open (pentest box).
flush ruleset

define SSH_SOURCES = { 10.1.0.0/24, 10.1.2.0/24, 10.1.3.0/24, 10.9.0.0/24 }

table inet filter {
	chain input {
		type filter hook input priority filter; policy drop;
		ct state established,related accept
		ct state invalid drop
		iif "lo" accept
		ip protocol icmp accept
		ip6 nexthdr ipv6-icmp accept
		ip saddr $SSH_SOURCES tcp dport 22 ct state new accept
		limit rate 5/minute burst 10 packets log prefix "nft-in-drop: " level info
	}
	chain forward {
		type filter hook forward priority filter; policy drop;
	}
	chain output {
		type filter hook output priority filter; policy accept;
	}
}
"""), r"""
# from a NEW ssh session (not the one that applied the rules), and from ollama-1 through the bridge (56.x), then:
sudo systemctl stop nft-rollback.timer
sudo systemctl enable nftables && sudo systemctl restart nftables
sudo nft list chain inet filter input | grep policy     # policy drop;
"""],
     check='Lab 2026-11-24: new SSH session from 10.1.2.198 OK; MCP <code>tools/list</code> = 12 tools with the claude_admin and codex_admin keys from .50.198 and with the bridge key from ollama-1; Open WebUI path <code>POST /server_health</code> through mcpo on .44 = 200 "healthy". Then <code>nftables</code> enabled + active; nft shows the four SSH sources merged as <code>10.9.0.0/24, 10.1.2.0/23, 10.1.0.0/24</code>. Rollback timer cancelled.',
     note='Rollback: <code>sudo nft flush ruleset</code> (immediate) and <code>sudo cp -p /etc/nftables.conf.pre-1076 /etc/nftables.conf</code> (persistent; the original is the empty Kali default). <b>Consequence:</b> anything that needs an inbound connection to kali-1 (a reverse shell, a Metasploit handler, an HTTP server for a payload) is blocked until a rule is added for that run. Dropped packets are logged with the prefix <code>nft-in-drop:</code>, rate-limited.')
end()

# ------------------------------------------------------------------ 58
section('s58', '58', 'MCP VM: Open Terminal workspaces (Coding, Antigravity) and the Google-only egress proxy',
        'Two Open Terminal servers in containers with <b>no network at all</b> (<code>--network=none</code>, read-only root, all capabilities dropped). Each serves a unix socket; a systemd socket on 127.0.0.1 (8128, 8129) relays to it on demand, and the ingress publishes them as <code>/term/coding/</code> and <code>/term/antigravity/</code>. The Antigravity container reaches the internet only through a unix-socket CONNECT proxy that allows a fixed list of Google hosts.')
step('58.1', 'Coding terminal image',
     'Base: Python 3.12 slim (Debian bookworm). Adds Java 17 + Maven + git for coding tasks and Open Terminal 0.17.21. Runs as uid 10001.',
     [('/opt/openwebui-coding-terminal/Dockerfile  (root:root 0644)', r"""
ARG BASE_IMAGE
FROM ${BASE_IMAGE}
RUN apt-get update \
 && apt-get install -y --no-install-recommends bash ca-certificates git maven openjdk-17-jdk-headless socat tini \
 && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir 'open-terminal==0.17.21' pytest ruff \
 && groupadd -g 10001 coder \
 && useradd -m -u 10001 -g 10001 -s /bin/bash coder \
 && install -d -o coder -g coder -m 0750 /home/coder/workspace
COPY start.sh /usr/local/bin/start-coding-terminal
ENV HOME=/home/coder PYTHONUNBUFFERED=1
USER 10001:10001
WORKDIR /home/coder/workspace
ENTRYPOINT ["/usr/bin/tini","-g","--","/bin/bash","/usr/local/bin/start-coding-terminal"]
"""), ('/opt/openwebui-coding-terminal/start.sh  (root:root 0644) - socat publishes the loopback server on the shared socket', r"""
#!/bin/bash
set -euo pipefail
socat UNIX-LISTEN:/run/terminal-bridge/terminal.sock,fork,mode=0660 TCP:127.0.0.1:8000 &
exec open-terminal run --host 127.0.0.1 --port 8000 --cwd /home/coder/workspace --isolated
"""), r"""
sudo docker build --build-arg BASE_IMAGE=python:3.12-slim-bookworm -t openwebui-coding-terminal:0.17.21 /opt/openwebui-coding-terminal
"""],
     check='<code>sudo docker image inspect openwebui-coding-terminal:0.17.21</code>: Env has <code>PYTHON_VERSION=3.12.16</code>, <code>HOME=/home/coder</code>; history shows the two RUN layers above. Lab image <code>sha256:491b7240de1d…</code>, built 2026-11-22. Dockerfile and start.sh measured.',
     nv=True,
     note='Tagged: the build command is reconstructed (the build-arg value is inferred from the image\'s Python 3.12.16 and the <code>python:3.12-slim-bookworm</code> image on the host, digest <code>sha256:935c3c5b1235…</code>). <b>Pin level:</b> open-terminal pinned; base image by tag; apt packages, pytest and ruff float. For a repeatable build, use the base digest and pin pytest/ruff.')
step('58.2', 'Coding terminal: key, units and socket relay',
     'The API key file is group-readable by gid 10001 so the container user can read it through a read-only bind mount; CORS allows only the chat origin.',
     [('1. key (no Vault entry exists; generate, then store it in Vault and in the Open WebUI terminal connection)', r"""
sudo install -d -o root -g owui-container-runtime -m 0750 /etc/openwebui-coding-terminal
openssl rand -hex 32 | sudo install -m 0440 -o root -g owui-container-runtime /dev/stdin /etc/openwebui-coding-terminal/api-key
"""), ('2. /etc/systemd/system/openwebui-coding-terminal.service  (root:root 0644)', r"""
[Unit]
Description=Open WebUI private coding terminal
Requires=docker.service
After=docker.service

[Service]
ExecStartPre=/usr/bin/install -d -m 0770 -o root -g 10001 /run/owui-coding-terminal
ExecStartPre=-/usr/bin/docker rm -f openwebui-coding-terminal
ExecStartPre=/usr/bin/rm -f /run/owui-coding-terminal/terminal.sock
ExecStart=/usr/bin/docker run --name openwebui-coding-terminal \
  --network=none --cap-drop=ALL --security-opt=no-new-privileges --read-only \
  --tmpfs /tmp:rw,nosuid,nodev,mode=1777,size=512m --memory=3g --cpus=2 --pids-limit=256 \
  --mount type=volume,src=openwebui-coding-workspace,dst=/home/coder \
  --mount type=bind,src=/run/owui-coding-terminal,dst=/run/terminal-bridge \
  --mount type=bind,src=/etc/openwebui-coding-terminal/api-key,dst=/run/terminal-api-key,readonly \
  -e OPEN_TERMINAL_API_KEY_FILE=/run/terminal-api-key \
  -e OPEN_TERMINAL_CORS_ALLOWED_ORIGINS=https://chat.int.example.internal \
  -e OPEN_TERMINAL_ENABLE_BROWSER=false -e OPEN_TERMINAL_ENABLE_DESKTOP=false \
  -e OPEN_TERMINAL_ENABLE_NOTEBOOKS=false -e OPEN_TERMINAL_MAX_SESSIONS=4 \
  -e OPEN_TERMINAL_EXECUTE_TIMEOUT=300 \
  -e TMPDIR=/home/coder/tmp \
  -e OPEN_TERMINAL_FILE_BROWSER_ROOT=/home/coder/workspace \
  openwebui-coding-terminal:0.17.21
ExecStop=/usr/bin/docker stop -t 10 openwebui-coding-terminal
Restart=on-failure
RestartSec=4

[Install]
WantedBy=multi-user.target
"""), ('3. /etc/systemd/system/openwebui-coding-terminal-proxy.socket and .service  (root:root 0644)', r"""
# openwebui-coding-terminal-proxy.socket
[Unit]
Description=Open WebUI coding terminal loopback connection

[Socket]
ListenStream=127.0.0.1:8128

[Install]
WantedBy=sockets.target

# openwebui-coding-terminal-proxy.service
[Unit]
Description=Relay Open WebUI to the isolated coding terminal
Requires=openwebui-coding-terminal.service
After=openwebui-coding-terminal.service

[Service]
ExecStart=/usr/lib/systemd/systemd-socket-proxyd --exit-idle-time=60s /run/owui-coding-terminal/terminal.sock
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
RestrictAddressFamilies=AF_INET AF_UNIX
"""), r"""
sudo docker volume create openwebui-coding-workspace
sudo systemctl daemon-reload
sudo systemctl enable --now openwebui-coding-terminal.service openwebui-coding-terminal-proxy.socket
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8128/openapi.json
"""],
     check='Container running with Net none, ReadonlyRootfs true, CapDrop [ALL], Memory 3 GiB, PidsLimit 256, User 10001:10001 (measured via <code>docker inspect</code>); <code>127.0.0.1:8128</code> owned by systemd; <code>/term/coding/openapi.json</code> through the ingress 200 (12.1); authenticated file listing in the workspace proved from Open WebUI on 2026-11-22. <code>/etc/openwebui-coding-terminal/api-key</code> measured as <code>-r--r----- root owui-container-runtime</code>, 65 bytes.',
     nv=False,
     note='<b>Vault:</b> the live keys are in <code>creds/apps/openwebui/toolhost/coding-terminal</code> #api_key and <code>creds/apps/openwebui/toolhost/antigravity-terminal</code> #api_key, #keyring_passphrase (copied unchanged 2026-11-24, OP #1076; stored without the trailing newline of the 65-byte files). To keep the key Open WebUI already has (Admin &gt; Settings &gt; Terminals) and the Antigravity keyring readable, restore instead of <code>openssl rand</code>: <code>{ vault kv get -field=api_key creds/apps/openwebui/toolhost/coding-terminal; echo; } | sudo install -m 0440 -o root -g owui-container-runtime /dev/stdin /etc/openwebui-coding-terminal/api-key</code> (same pattern for the two Antigravity files). A newly generated key must be entered in Admin &gt; Settings &gt; Terminals. <code>OPEN_TERMINAL_CORS_ALLOWED_ORIGINS</code> still names only <code>chat.int</code>; the backend proxies terminal calls, so the public name has not needed it.')
step('58.3', 'Antigravity terminal: image (Google Antigravity CLI on top of the coding image)',
     'Adds the <code>agy</code> CLI (version 1.5.14, verified by sha512), a gnome-keyring for its stored Google token, and bubblewrap. Auto-update is disabled; updates are a rebuild.',
     [r"""
sudo install -d -m 0755 /opt/openwebui-antigravity
cd /opt/openwebui-antigravity
sudo curl -fsSL -o agy.download \
  https://storage.googleapis.com/antigravity-public/antigravity-cli/1.5.14-5302690847260672/linux-x64/cli_linux_x64.tar.gz
echo "83311d3f354567612dc16c1ae2ea9b503d6f6833aa4e138d39aa229da3f3bb99b0e4d7cca0bce4796b0060d6a51d8113eb7449ed5dc0e7900bf217107ea5bff9  agy.download" | sha512sum -c
sudo tar -xzf agy.download antigravity && sudo mv antigravity agy && sudo chmod 0755 agy     # lab agy sha256 37873b80…
""", ('/opt/openwebui-antigravity/release.json  (root:root 0644; excluded from the build context)', r"""
{
  "version": "1.5.14",
  "url": "https://storage.googleapis.com/antigravity-public/antigravity-cli/1.5.14-5302690847260672/linux-x64/cli_linux_x64.tar.gz",
  "sha512": "83311d3f354567612dc16c1ae2ea9b503d6f6833aa4e138d39aa229da3f3bb99b0e4d7cca0bce4796b0060d6a51d8113eb7449ed5dc0e7900bf217107ea5bff9"
}
"""), ('/opt/openwebui-antigravity/Dockerfile and .dockerignore  (root:root 0644)', r"""
FROM openwebui-coding-terminal:0.17.21
USER root
RUN apt-get update \
 && apt-get install -y --no-install-recommends dbus dbus-x11 gnome-keyring libsecret-tools bubblewrap curl \
 && rm -rf /var/lib/apt/lists/*
COPY agy /usr/local/bin/agy
COPY start-antigravity.sh /usr/local/bin/start-antigravity
COPY antigravity-signin /usr/local/bin/antigravity-signin
RUN chmod 0755 /usr/local/bin/agy /usr/local/bin/antigravity-signin
USER 10001:10001
ENV AGY_CLI_DISABLE_AUTO_UPDATE=true
ENTRYPOINT ["/usr/bin/tini","-g","--","/usr/bin/dbus-run-session","--","/bin/bash","/usr/local/bin/start-antigravity"]

# .dockerignore
agy.download
release.json
"""), ('/opt/openwebui-antigravity/start-antigravity.sh  (root:root 0644)', r"""
#!/bin/bash
set -euo pipefail
export XDG_RUNTIME_DIR=/tmp/antigravity-runtime
install -d -m 0700 "$XDG_RUNTIME_DIR"
gnome-keyring-daemon --unlock --components=secrets < /run/keyring-passphrase >/dev/null
socat TCP-LISTEN:3128,bind=127.0.0.1,fork,reuseaddr UNIX-CONNECT:/run/antigravity-outbound/proxy.sock &
export HTTPS_PROXY=http://127.0.0.1:3128 HTTP_PROXY=http://127.0.0.1:3128
export https_proxy="$HTTPS_PROXY" http_proxy="$HTTP_PROXY"
export NO_PROXY=localhost,127.0.0.1,::1 no_proxy=localhost,127.0.0.1,::1
exec /bin/bash /usr/local/bin/start-coding-terminal
"""), ('/opt/openwebui-antigravity/antigravity-signin  (root:root 0644)', r"""
#!/bin/sh
# Select Google's official SSH authorization-code flow in the remote terminal.
export SSH_CONNECTION='127.0.0.1 30000 127.0.0.1 22'
exec /usr/local/bin/agy "$@"
"""), r"""
sudo docker build -t openwebui-antigravity:1.5.14 /opt/openwebui-antigravity
sudo docker tag openwebui-antigravity:1.5.14 openwebui-antigravity:installed      # the unit runs :installed
"""],
     check='<code>sha512sum agy.download</code> starts <code>83311d3f354567612dc1</code> (= release.json, measured); <code>sudo docker images</code> shows <code>openwebui-antigravity:1.5.14</code> and <code>:installed</code> with the same id (lab <code>sha256:32b1c9b981f4…</code>). Files measured.',
     nv=True,
     note='Tagged: the download/extract/build commands are reconstructed from release.json, the files and the two tags. The archive holds a single file <code>antigravity</code>, installed as <code>agy</code>.')
step('58.4', 'Antigravity egress proxy (Google hosts only) and the terminal units',
     'A tiny CONNECT proxy, socket-activated on a unix socket that only group 10001 can open. It allows port 443 to a fixed list of Google endpoints, refuses any address that is not globally routable (no LAN, no metadata), caps concurrency at 24 and runs as a DynamicUser with 128 MB.',
     [('/opt/openwebui-antigravity/google-proxy.py  (root:root 0644, sha256 a3c1dbe0…)', r"""
import ipaddress
import re
import select
import socket
import socketserver
import threading

GOOGLE_HOSTS = {
    "accounts.google.com", "oauth2.googleapis.com", "openidconnect.googleapis.com",
    "antigravity.google", "www.antigravity.google", "antigravity.googleapis.com",
    "cloudcode-pa.googleapis.com", "daily-cloudcode-pa.googleapis.com",
    "businessaicode.googleapis.com",
    "aiplatform.googleapis.com", "generativelanguage.googleapis.com",
    "www.googleapis.com", "www.gstatic.com",
}
TARGET = re.compile(rb"CONNECT ([a-zA-Z0-9.-]+):443 HTTP/1\.[01]")
AVAILABLE = threading.BoundedSemaphore(24)

def dial(host):
    for family, kind, protocol, _, address in socket.getaddrinfo(
        host, 443, type=socket.SOCK_STREAM
    ):
        ip = ipaddress.ip_address(address[0])
        if not ip.is_global or ip.is_multicast:
            continue
        upstream = socket.socket(family, kind, protocol)
        upstream.settimeout(8)
        try:
            upstream.connect(address)
            return upstream
        except OSError:
            upstream.close()
    raise OSError("Unable to connect to the Google endpoint")

class ConnectProxy(socketserver.BaseRequestHandler):
    def reply(self, status):
        self.request.sendall(b"HTTP/1.1 " + status + b"\r\n\r\n")

    def handle(self):
        if not AVAILABLE.acquire(blocking=False):
            self.reply(b"503 Service Unavailable")
            return
        try:
            self.tunnel()
        except (OSError, ValueError):
            pass
        finally:
            AVAILABLE.release()

    def tunnel(self):
        client = self.request
        client.settimeout(10)
        data = bytearray()
        while b"\r\n\r\n" not in data and len(data) < 8192:
            packet = client.recv(8192 - len(data))
            if not packet:
                return
            data.extend(packet)
        headers, separator, remainder = bytes(data).partition(b"\r\n\r\n")
        first_line = headers.partition(b"\r\n")[0]
        match = TARGET.fullmatch(first_line)
        if not separator or not match:
            self.reply(b"400 Bad Request")
            return
        host = match[1].decode("ascii").lower().rstrip(".")
        if host not in GOOGLE_HOSTS:
            print("Denied CONNECT to", host, flush=True)
            self.reply(b"403 Forbidden")
            return
        try:
            upstream = dial(host)
        except OSError:
            self.reply(b"502 Bad Gateway")
            return
        with upstream:
            self.reply(b"200 Connection Established")
            if remainder:
                upstream.sendall(remainder)
            peers = {client: upstream, upstream: client}
            while True:
                pending, _, _ = select.select(list(peers), [], [], 180)
                if not pending:
                    return
                for source in pending:
                    chunk = source.recv(65536)
                    if not chunk:
                        return
                    peers[source].sendall(chunk)

server = socketserver.ThreadingUnixStreamServer(
    "", ConnectProxy, bind_and_activate=False
)
server.daemon_threads = True
server.socket.close()
server.socket = socket.socket(fileno=3)
server.serve_forever()
"""), ('/etc/systemd/system/openwebui-antigravity-egress.socket and .service  (root:root 0644)', r"""
# openwebui-antigravity-egress.socket
[Unit]
Description=Private Google egress socket for Open WebUI Antigravity

[Socket]
ListenStream=/run/owui-antigravity-egress/proxy.sock
SocketMode=0660
SocketUser=root
SocketGroup=owui-container-runtime
DirectoryMode=0755
RemoveOnStop=yes

[Install]
WantedBy=sockets.target

# openwebui-antigravity-egress.service
[Unit]
Description=Restricted Google HTTPS proxy for Open WebUI Antigravity

[Service]
ExecStart=/usr/bin/python3 /opt/openwebui-antigravity/google-proxy.py
DynamicUser=yes
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6
MemoryMax=128M
TasksMax=48
"""), ('secrets: /etc/openwebui-antigravity/{api-key,keyring-passphrase}  (root:owui-container-runtime 0440, dir 0750)', r"""
sudo install -d -o root -g owui-container-runtime -m 0750 /etc/openwebui-antigravity
openssl rand -hex 32 | sudo install -m 0440 -o root -g owui-container-runtime /dev/stdin /etc/openwebui-antigravity/api-key
openssl rand -hex 32 | sudo install -m 0440 -o root -g owui-container-runtime /dev/stdin /etc/openwebui-antigravity/keyring-passphrase
"""), ('/etc/systemd/system/openwebui-antigravity.service  (root:root 0644)', r"""
[Unit]
Description=Open WebUI private Google Antigravity workspace
Requires=docker.service openwebui-antigravity-egress.socket
After=docker.service openwebui-antigravity-egress.socket

[Service]
ExecStartPre=/usr/bin/install -d -m 0770 -o root -g 10001 /run/owui-antigravity-terminal
ExecStartPre=-/usr/bin/docker rm -f openwebui-antigravity
ExecStartPre=/usr/bin/rm -f /run/owui-antigravity-terminal/terminal.sock
ExecStart=/usr/bin/docker run --name openwebui-antigravity \
  --network=none --cap-drop=ALL --security-opt=no-new-privileges --read-only \
  --tmpfs /tmp:rw,nosuid,nodev,mode=1777,size=512m --memory=3g --cpus=2 --pids-limit=256 \
  --mount type=volume,src=openwebui-antigravity-workspace,dst=/home/coder \
  --mount type=bind,src=/run/owui-antigravity-terminal,dst=/run/terminal-bridge \
  --mount type=bind,src=/run/owui-antigravity-egress,dst=/run/antigravity-outbound,readonly \
  --mount type=bind,src=/etc/openwebui-antigravity/api-key,dst=/run/terminal-api-key,readonly \
  --mount type=bind,src=/etc/openwebui-antigravity/keyring-passphrase,dst=/run/keyring-passphrase,readonly \
  -e OPEN_TERMINAL_API_KEY_FILE=/run/terminal-api-key \
  -e OPEN_TERMINAL_CORS_ALLOWED_ORIGINS=https://chat.int.example.internal \
  -e OPEN_TERMINAL_ENABLE_BROWSER=false -e OPEN_TERMINAL_ENABLE_DESKTOP=false \
  -e OPEN_TERMINAL_ENABLE_NOTEBOOKS=false -e OPEN_TERMINAL_MAX_SESSIONS=3 \
  -e OPEN_TERMINAL_EXECUTE_TIMEOUT=30 \
  -e OPEN_TERMINAL_FILE_BROWSER_ROOT=/home/coder/workspace \
  openwebui-antigravity:installed
ExecStop=/usr/bin/docker stop -t 10 openwebui-antigravity
Restart=on-failure
RestartSec=4

[Install]
WantedBy=multi-user.target
"""), ('/etc/systemd/system/openwebui-antigravity-proxy.socket and .service  (root:root 0644)', r"""
# openwebui-antigravity-proxy.socket
[Unit]
Description=Open WebUI Antigravity loopback connection

[Socket]
ListenStream=127.0.0.1:8129

[Install]
WantedBy=sockets.target

# openwebui-antigravity-proxy.service
[Unit]
Description=Relay Open WebUI to the private Antigravity terminal
Requires=openwebui-antigravity.service
After=openwebui-antigravity.service

[Service]
ExecStart=/usr/lib/systemd/systemd-socket-proxyd --exit-idle-time=60s /run/owui-antigravity-terminal/terminal.sock
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
RestrictAddressFamilies=AF_INET AF_UNIX
"""), r"""
sudo docker volume create openwebui-antigravity-workspace
sudo systemctl daemon-reload
sudo systemctl enable --now openwebui-antigravity-egress.socket openwebui-antigravity.service openwebui-antigravity-proxy.socket
"""],
     check='Measured: egress socket <code>/run/owui-antigravity-egress/proxy.sock</code> group <code>owui-container-runtime</code> 0660; egress service runs as a dynamic user (<code>openwebui-antigravity-egress</code>, uid 62666 at the time); the container has Net none and the 5 mounts above; <code>127.0.0.1:8129</code> owned by systemd; ingress <code>/term/antigravity/openapi.json</code> 200 (12.1). Secret files measured as <code>-r--r----- root owui-container-runtime</code>, 65 bytes each.',
     nv=False,
     note='Inside the container a CONNECT to any host not in the list gets 403 and is logged by the egress service (<code>journalctl -u openwebui-antigravity-egress</code>, "Denied CONNECT to ...").')
step('58.5', 'Manual, not reproducible by script: Google sign-in for Antigravity',
     'The Antigravity CLI keeps a Google OAuth token in the container\'s keyring (inside the <code>openwebui-antigravity-workspace</code> volume). Getting it needs a person with the Google account to finish an authorization-code flow in a browser.',
     [r"""
# in the Antigravity Workspace terminal (Open WebUI > Terminals), as the signed-in user:
antigravity-signin          # prints a Google URL; open it in your own browser, sign in, paste the code back
# the token lands in gnome-keyring, unlocked at start from /run/keyring-passphrase
"""],
     check='Running <code>agy</code> in the workspace no longer asks for a sign-in. Not re-done for this guide.',
     nv=True,
     note='Rebuilding with a <b>new</b> keyring passphrase or a new workspace volume loses the stored token: sign in again. Keep the volume (<code>docker volume</code> backup) if you want to avoid that.')
end()

# ------------------------------------------------------------------ 59
section('s59', '59', 'MCP VM: Systems Admin broker and its private SSH endpoint; rebuild checklist',
        'The "Systems Admin (SSH)" tool in Open WebUI sends one JSON line to a broker over a unix socket and gets one JSON line back. The broker holds the SSH keys and can do only a fixed set of read-mostly actions on three hosts: this host (via a private sshd on 127.0.0.1:22270), SonarQube .76 and Graylog .12. The app nodes reach the socket through the relay in 8.3 (MCP VM side) and 9.9 (node side); this section is everything behind it.')
step('59.1', 'Workspace and staging directories',
     'Files move only between the workspace (<code>incoming</code> = uploads for the tool to push, <code>outgoing</code> = pulled files) and a chrooted staging directory.',
     [r"""
sudo install -d -o labadmin -g owui-ops-broker -m 2750 /srv/openwebui-workspace /srv/openwebui-workspace/incoming
sudo install -d -o labadmin -g owui-ops-broker -m 2770 /srv/openwebui-workspace/outgoing
sudo install -d -o root -g root -m 0755 /srv/openwebui-ops-remote                        # chroot root must be root-owned, not writable
sudo install -d -o owui-ops-file -g owui-ops-file -m 0700 /srv/openwebui-ops-remote/staging
sudo install -d -o owui-ops-broker -g owui-ops-broker -m 0700 /var/lib/openwebui-ops-broker
"""],
     check='<code>ls -ld</code> matches the measured state: workspace <code>drwxr-s--- labadmin owui-ops-broker</code>, incoming <code>drwxr-s---</code>, outgoing <code>drwxrws---</code>, <code>/srv/openwebui-ops-remote</code> <code>drwxr-xr-x root root</code>, staging <code>drwx------ owui-ops-file</code>, <code>/var/lib/openwebui-ops-broker</code> <code>drwx------ owui-ops-broker</code>.',
     nv=False)
step('59.2', 'Private sshd on 127.0.0.1:22270 (diagnostics + chrooted SFTP)',
     'A second sshd instance with its own config, loopback only, two accounts: <code>owui-ops-diag</code> runs a fixed diagnostics script (forced command), <code>owui-ops-file</code> gets chrooted internal-sftp only. It reuses the host ed25519 key.',
     [('/etc/ssh/openwebui-ops/sshd_config  (root:root 0644, sha256 8faddede…)', r"""
Port 22270
ListenAddress 127.0.0.1
AddressFamily inet
PidFile /run/openwebui-ops-sshd.pid
HostKey /etc/ssh/ssh_host_ed25519_key
AuthorizedKeysFile /etc/ssh/openwebui-ops/%u
AllowUsers owui-ops-diag owui-ops-file
AuthenticationMethods publickey
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin no
PermitUserEnvironment no
PermitTTY no
DisableForwarding yes
UsePAM yes
Subsystem sftp internal-sftp
Match User owui-ops-diag
    ForceCommand /usr/bin/python3 /opt/openwebui-ops/diagnostics.py
Match User owui-ops-file
    ChrootDirectory /srv/openwebui-ops-remote
    ForceCommand internal-sftp -d /staging
"""), ('/etc/systemd/system/openwebui-ops-sshd.service  (root:root 0644)', r"""
[Unit]
Description=Open WebUI local SSH and file transfer endpoint
After=network.target

[Service]
ExecStart=/usr/sbin/sshd -D -e -f /etc/ssh/openwebui-ops/sshd_config
Restart=on-failure
RestartSec=2s

[Install]
WantedBy=multi-user.target
"""), ('/opt/openwebui-ops/diagnostics.py  (root:root 0644, sha256 1db30658…) - the forced command', r"""
import base64
import itertools
import json
import os
from pathlib import Path
import subprocess

ROOTS = (Path("/srv/openwebui-workspace"), Path("/var/log"))
SERVICES = {"ollama", "open-webui", "jadx-headless-mcp", "ghidra-headless-mcp", "nginx", "ssh"}
DIAGNOSTICS = {
    "uptime": ["/usr/bin/uptime"],
    "disk": ["/usr/bin/df", "-h", "/", "/srv/openwebui-workspace"],
    "memory": ["/usr/bin/free", "-h"],
    "processes": ["/usr/bin/ps", "-eo", "pid,user,comm,%cpu,%mem", "--sort=-%cpu"],
}

def output(command):
    result = subprocess.run(command, capture_output=True, timeout=10)
    return {"exit_code": result.returncode, "output": (result.stdout + result.stderr).decode(errors="replace")[:12000]}

def run(req):
    action = req["action"]
    if action == "list":
        path = Path(req["path"]).resolve(strict=True)
        if not any(path.is_relative_to(root) for root in ROOTS):
            raise ValueError("Directory must be under /srv/openwebui-workspace or /var/log")
        with os.scandir(path) as entries:
            return {"path": str(path), "entries": [
                {"name": e.name, "directory": e.is_dir(follow_symlinks=False), "symlink": e.is_symlink()}
                for e in itertools.islice(entries, 100)
            ]}
    if action == "diagnostic" and req["check"] in DIAGNOSTICS:
        return output(DIAGNOSTICS[req["check"]])
    if action in {"status", "logs"} and req["service"] in SERVICES:
        unit = req["service"] + ".service"
        if action == "status":
            return output(["/usr/bin/systemctl", "show", "--property=ActiveState,SubState,MainPID,ExecMainStatus", unit])
        lines = min(max(int(req["lines"]), 1), 100)
        return output(["/usr/bin/journalctl", "--no-pager", "--since=-24h", "-o", "short-iso", "-u", unit, "-n", str(lines)])
    raise ValueError("Unsupported diagnostic or service")

try:
    raw = os.environ.get("SSH_ORIGINAL_COMMAND", "")
    if len(raw) > 4096:
        raise ValueError("Request too long")
    reply = run(json.loads(base64.b64decode(raw, altchars=b"-_", validate=True)))
except (KeyError, OSError, ValueError, subprocess.TimeoutExpired) as error:
    reply = {"error": str(error)}
print(json.dumps(reply))
"""), ('keys: generated for the broker, public halves pinned here (root:root 0644)', r"""
sudo -u owui-ops-broker ssh-keygen -t ed25519 -N '' -C openwebui-ops-diagnostic -f /var/lib/openwebui-ops-broker/diagnostic
sudo -u owui-ops-broker ssh-keygen -t ed25519 -N '' -C openwebui-ops-transfer   -f /var/lib/openwebui-ops-broker/transfer
sudo install -d -m 0755 /etc/ssh/openwebui-ops
printf 'restrict %s\n' "$(sudo cat /var/lib/openwebui-ops-broker/diagnostic.pub)" | sudo install -m 0644 /dev/stdin /etc/ssh/openwebui-ops/owui-ops-diag
printf 'restrict %s\n' "$(sudo cat /var/lib/openwebui-ops-broker/transfer.pub)"   | sudo install -m 0644 /dev/stdin /etc/ssh/openwebui-ops/owui-ops-file
# the broker pins this host's ed25519 key for 127.0.0.1:22270 (root:root 0644)
echo "[127.0.0.1]:22270 $(cut -d' ' -f1,2 /etc/ssh/ssh_host_ed25519_key.pub)" | sudo install -m 0644 /dev/stdin /var/lib/openwebui-ops-broker/known_hosts
sudo install -d -m 0755 /opt/openwebui-ops     # put diagnostics.py and broker.py (59.3) here, root 0644
sudo sshd -t -f /etc/ssh/openwebui-ops/sshd_config
sudo systemctl daemon-reload && sudo systemctl enable --now openwebui-ops-sshd
""")],
     check='<code>ss -ltn</code> shows <code>127.0.0.1:22270</code> (sshd); <code>/etc/ssh/openwebui-ops/owui-ops-diag</code> = <code>restrict ssh-ed25519 … openwebui-ops-diagnostic</code>, <code>owui-ops-file</code> = <code>restrict ssh-ed25519 … openwebui-ops-transfer</code>; <code>/var/lib/openwebui-ops-broker/known_hosts</code> root 0644. Config, unit, script and file modes measured.',
     nv=False,
     note='The key-generation and known_hosts lines are reconstructions (the resulting files and modes are measured; the exact known_hosts line format was not read). <code>owui-ops-diag</code> needs shell <code>/bin/sh</code> for the ForceCommand (same gotcha as 8.3) and is in group <code>owui-ops-broker</code> so it can list the workspace.')
step('59.3', 'The broker: code, socket and service',
     'Socket-activated (fd 3). It dispatches by <code>host</code>: this host (diagnostics over 22270, push/pull files with scp as <code>owui-ops-file</code>), <code>owui-sonarqube@10.1.0.76</code> and <code>owui-graylog@10.1.0.12</code> with their own keys and pinned host keys. systemd limits its network to localhost plus exactly .12 and .76.',
     [('/opt/openwebui-ops/broker.py  (root:root 0644, sha256 92d3dd5f…)', r"""
import base64
import json
import os
from pathlib import Path
import re
import socket
import socketserver
import stat
import subprocess
import tempfile

WORK = Path("/srv/openwebui-workspace")
KEYS = Path("/var/lib/openwebui-ops-broker")
SOCKET = "/var/lib/open-webui/ops-socket/broker.sock"
LOCAL_HOSTS = {"ollama1", "ollama-1", "10.1.0.44"}
SONAR_HOSTS = {"sonarqube", "sonar", "sonar.int.example.internal", "10.1.0.76"}
GRAYLOG_HOSTS = {"graylog", "graylog.int.example.internal", "10.1.0.12"}
MAX_SIZE = 16 * 1024 * 1024
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
COMMON = ["-oBatchMode=yes", "-oIdentitiesOnly=yes", "-oStrictHostKeyChecking=yes",
          "-oHostKeyAlgorithms=ssh-ed25519",
          "-oConnectTimeout=5", "-oGlobalKnownHostsFile=/dev/null", "-oClearAllForwardings=yes"]

def run(argv):
    result = subprocess.run(argv, capture_output=True, timeout=40, text=True)
    if result.returncode:
        raise ValueError((result.stderr.strip() or result.stdout.strip() or "SSH operation failed")[:700])
    return result.stdout

def host_key_file(name):
    return "-oUserKnownHostsFile=" + str(KEYS / name)

def sonarqube(req):
    if req["action"] not in {"list", "status", "logs", "diagnostic"}:
        raise ValueError("SonarQube supports read-only diagnostics and log directory listing")
    payload = base64.urlsafe_b64encode(json.dumps(req).encode()).decode()
    return json.loads(run(["/usr/bin/ssh", "-n", "-F", "/dev/null", "-p", "22", *COMMON,
                           host_key_file("sonarqube-known-hosts"), "-i", str(KEYS / "sonarqube-diagnostics"),
                           "owui-sonarqube@10.1.0.76", payload]))

def graylog(req):
    action = req["action"]
    if action in {"list", "read_remote_text"}:
        path = req["path"].encode("utf-8")
        if not path or len(path) > 1024:
            raise ValueError("Expected a path up to 1024 bytes")
        encoded = base64.urlsafe_b64encode(path).decode("ascii")
        operation = "browse" if action == "list" else "read-text"
        command = f"{operation} {encoded}"
    elif action == "diagnostic" and req["check"] in {"health", "uptime"}:
        command = req["check"]
    elif action == "status" and req["service"] in {"graylog", "graylog-server", "graylog-server.service"}:
        command = "status"
    elif action == "logs" and req["service"] in {"graylog", "graylog-server", "graylog-server.service"}:
        lines = min(max(int(req["lines"]), 1), 100)
        command = f"logs {lines}"
    elif action == "application_logs":
        lines = min(max(int(req["lines"]), 1), 100)
        command = f"app-logs {lines}"
    else:
        raise ValueError("Graylog supports read-only status, logs, journal, health, uptime, directory listings, and approved text reads")
    output = run(["/usr/bin/ssh", "-n", "-F", "/dev/null", "-p", "22", *COMMON,
                  host_key_file("graylog-known-hosts"), "-i", str(KEYS / "graylog-diagnostics"),
                  "owui-graylog@10.1.0.12", command])
    if action in {"list", "read_remote_text"} or command == "health":
        return json.loads(output)
    return {"exit_code": 0, "output": output}

def copy(source, destination):
    return run(["/usr/bin/prlimit", "--fsize=" + str(MAX_SIZE), "--", "/usr/bin/scp",
                "-P", "22270", *COMMON, host_key_file("known_hosts"), "-i", str(KEYS / "transfer"), str(source), str(destination)])

def read_text(name):
    if not isinstance(name, str) or not NAME.fullmatch(name):
        raise ValueError("Use a single workspace filename")
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    try:
        with os.fdopen(os.open(WORK / "incoming" / name, flags), "rb") as file:
            if not stat.S_ISREG(os.fstat(file.fileno()).st_mode):
                raise ValueError("Expected a regular file")
            data = file.read(16385)
        if len(data) > 16384:
            raise ValueError("Text preview is limited to files of 16 KiB")
        text = data.decode("utf-8")
        if "\x00" in text:
            raise ValueError("Expected a UTF-8 text file")
        return {"filename": name, "text": text}
    except UnicodeDecodeError as error:
        raise ValueError("Expected a UTF-8 text file") from error

def transfer(action, name):
    if not isinstance(name, str) or not NAME.fullmatch(name):
        raise ValueError("Use a single filename of up to 128 letters, numbers, dots, underscores, or hyphens")
    remote = "owui-ops-file@127.0.0.1:/staging/" + name
    if action == "push":
        with tempfile.TemporaryDirectory(dir=KEYS) as tmp:
            upload = Path(tmp) / name
            flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
            with os.fdopen(os.open(WORK / "incoming" / name, flags), "rb") as source:
                attrs = os.fstat(source.fileno())
                if not stat.S_ISREG(attrs.st_mode) or attrs.st_size > MAX_SIZE:
                    raise ValueError("Expected a regular file of at most 16 MiB")
                with upload.open("wb") as dest:
                    data = source.read(MAX_SIZE + 1)
                    if len(data) > MAX_SIZE:
                        raise ValueError("File exceeded 16 MiB")
                    dest.write(data)
            copy(upload, remote)
        return {"uploaded": name, "remote_path": "/staging/" + name}
    dest = WORK / "outgoing" / name
    if dest.exists() or dest.is_symlink():
        raise ValueError("A file with that name already exists in outgoing")
    fd, temporary = tempfile.mkstemp(prefix=".download-", dir=dest.parent)
    os.close(fd)
    try:
        copy(remote, temporary)
        os.chmod(temporary, 0o644)
        os.link(temporary, dest)
    finally:
        os.unlink(temporary)
    return {"downloaded": name, "workspace_path": str(dest)}

def dispatch(req):
    host = req.get("host")
    if host in SONAR_HOSTS:
        return sonarqube(req)
    if host in GRAYLOG_HOSTS:
        return graylog(req)
    if host not in LOCAL_HOSTS:
        raise ValueError("Approved hosts: ollama1, sonar.int.example.internal, and graylog.int.example.internal")
    action = req["action"]
    if action == "read_text":
        return read_text(req["filename"])
    if action in {"push", "pull"}:
        return transfer(action, req["filename"])
    if action not in {"list", "status", "logs", "diagnostic"}:
        raise ValueError("Unsupported action")
    payload = base64.urlsafe_b64encode(json.dumps(req).encode()).decode()
    return json.loads(run(["/usr/bin/ssh", "-n", "-F", "/dev/null", "-p", "22270", *COMMON,
                           host_key_file("known_hosts"),
                           "-i", str(KEYS / "diagnostic"), "owui-ops-diag@127.0.0.1", payload]))

class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        self.connection.settimeout(5)
        try:
            line = self.rfile.readline(4097)
            if len(line) > 4096:
                raise ValueError("Request too long")
            reply = dispatch(json.loads(line))
        except (KeyError, TypeError, OSError, ValueError, subprocess.TimeoutExpired) as error:
            reply = {"error": str(error)}
        self.wfile.write((json.dumps(reply) + "\n").encode())

server = socketserver.UnixStreamServer(SOCKET, Handler, bind_and_activate=False)
server.socket.close()
server.socket = socket.socket(fileno=3)
server.serve_forever()
"""), ('/etc/systemd/system/openwebui-ops-broker.socket  (root:root 0644) - base unit; the relay drop-in from 8.3 step 6 moves the socket to /srv/owui-ops-relay/run/broker.sock', r"""
[Unit]
Description=Private socket for Open WebUI Systems Admin

[Socket]
ListenStream=/var/lib/open-webui/ops-socket/broker.sock
SocketMode=0600
DirectoryMode=0700
RemoveOnStop=yes

[Install]
WantedBy=sockets.target
"""), ('/etc/systemd/system/openwebui-ops-broker.service + drop-ins  (root:root 0644)', r"""
# openwebui-ops-broker.service
[Unit]
Description=Open WebUI Systems Admin broker
Requires=openwebui-ops-sshd.service
After=openwebui-ops-sshd.service

[Service]
User=owui-ops-broker
Group=owui-ops-broker
ExecStart=/usr/bin/python3 /opt/openwebui-ops/broker.py
NoNewPrivileges=yes
PrivateTmp=yes
ProtectSystem=strict
ProtectHome=yes
RestrictAddressFamilies=AF_INET AF_UNIX
IPAddressDeny=any
IPAddressAllow=localhost
ReadWritePaths=/var/lib/openwebui-ops-broker /srv/openwebui-workspace/outgoing

# openwebui-ops-broker.service.d/graylog.conf
[Service]
IPAddressAllow=10.1.0.12/32

# openwebui-ops-broker.service.d/sonarqube.conf
[Service]
IPAddressAllow=10.1.0.76/32
"""), ('remote keys (generated here; the public halves go into the restricted accounts on .76 and .12)', r"""
sudo -u owui-ops-broker ssh-keygen -t ed25519 -N '' -f /var/lib/openwebui-ops-broker/sonarqube-diagnostics
sudo -u owui-ops-broker ssh-keygen -t ed25519 -N '' -f /var/lib/openwebui-ops-broker/graylog-diagnostics
ssh-keyscan -t ed25519 10.1.0.76 | sudo -u owui-ops-broker tee /var/lib/openwebui-ops-broker/sonarqube-known-hosts >/dev/null
ssh-keyscan -t ed25519 10.1.0.12 | sudo -u owui-ops-broker tee /var/lib/openwebui-ops-broker/graylog-known-hosts  >/dev/null
sudo chmod 0600 /var/lib/openwebui-ops-broker/*-known-hosts
# compare both host keys with the hosts out of band before trusting them
"""), r"""
sudo systemctl daemon-reload
sudo systemctl enable --now openwebui-ops-broker.socket        # the .service is started per connection batch by the socket
# then install the relay drop-in and account from section 8.3 (steps 1-7)
"""],
     check='Measured: <code>systemctl show openwebui-ops-broker.service -p DropInPaths</code> lists <code>graylog.conf</code> and <code>sonarqube.conf</code>; the socket unit carries the 8.3 drop-in <code>10-relay.conf</code>; <code>/var/lib/openwebui-ops-broker</code> holds <code>diagnostic, transfer, sonarqube-diagnostics, graylog-diagnostics</code> (0600, owner owui-ops-broker, <code>.pub</code> files beside them), <code>sonarqube-known-hosts</code>, <code>graylog-known-hosts</code> (0600) and <code>known_hosts</code> (root 0644). End to end: the C6 smoke after cutover ran a real <code>uptime</code> through the tool from both app nodes (8.3 check).',
     nv=False,
     note='<b>Out of scope here, needed for the SonarQube and Graylog actions:</b> the restricted accounts <code>owui-sonarqube</code> on sonar .76 and <code>owui-graylog</code> on graylog .12 (forced-command scripts that accept the payloads above). They were not inspected for this guide; document them with those hosts. <b>Vault:</b> the four live pairs are in <code>creds/apps/openwebui/toolhost/ops-broker-diagnostic</code>, <code>…/ops-broker-transfer</code>, <code>…/ops-broker-sonarqube-diagnostics</code>, <code>…/ops-broker-graylog-diagnostics</code>, each #private_key, #public_key (copied unchanged 2026-11-24, OP #1076). Restoring them (<code>vault kv get -field=private_key … | sudo -u owui-ops-broker install -m 0600 /dev/stdin /var/lib/openwebui-ops-broker/&lt;name&gt;</code>, .pub 0644/0600 as listed in 59.1) keeps the public halves on .76, .12 and in 59.2 valid; generating new ones means re-installing them there. The stale socket path <code>/var/lib/open-webui/ops-socket/</code> still exists from before the cutover (empty socket file, root 0700).')
step('59.4', 'Rebuild checklist for the MCP VM (in order) and what cannot be scripted',
     'Use this list to confirm a rebuilt host is complete before pointing the app nodes at it.',
     [r"""
# 1. 51.1-51.6  VM + GPUs, driver, Docker, accounts, ufw (no 80/443 rules), node_exporter
# 2. 52.1-52.5  Ollama 0.40.16 + drop-in + preload/unload + 3 models + gb10-ai-exporter
# 3. 53-58      Burp, Ghidra, JADX, Wazuh, Veeam, Kali (+ kali-1 key line), terminals + egress
# 4. 59.1-59.3  broker, private sshd, keys on .76/.12
# 5. section 8  ingress cert (int-EXAMPLE-CA), owui-sidecars vhost, JADX bearer map, ufw 8443; relay account + socket drop-in
# 6. section 32 mcp-clickhouse
# 7. new keys?  update Vault AND the matching Open WebUI connection (table in 50)
# 8. prove it:  12.1 from owui-a and owui-b; 12.3 inside both containers; Systems Admin "uptime" from each node
sudo ss -ltnp | awk '{print $4}' | sort      # expected: 22, *:11434, 0.0.0.0:9835, *:9100, .44:8443, and loopback
                                              # 1351 8000 8128 8129 8650 8765 8790 8791 8794 9876 22270
"""],
     check='The listener list equals the one measured on 2026-11-24 (above), every unit in the 50 inventory is <code>active</code> (or socket-activated), and 12.1 gives the same codes as recorded there.',
     nv=True,
     note='<b>Steps that need a person and cannot be scripted:</b> (1) Burp Suite Pro running on WinDesk3 with the MCP server enabled in the extension (53.4); (2) Google sign-in for the Antigravity CLI (58.5); (3) comparing new SSH host keys out of band (WinDesk3, kali-1, .76, .12); (4) the Ghidra zip and the JADX jar come from their pinned upstream releases, checked by sha256 (54.1, 54.4; JADX saved copy in <code>configs/ollama1/artifacts/jadx-headless-mcp/</code>). <b>Host secrets now in Vault</b> (copied unchanged 2026-11-24, OP #1076) under <code>creds/apps/openwebui/toolhost/</code>: <code>coding-terminal</code> #api_key; <code>antigravity-terminal</code> #api_key, #keyring_passphrase; <code>kali-bridge-ssh</code>, <code>ops-broker-diagnostic</code>, <code>ops-broker-transfer</code>, <code>ops-broker-sonarqube-diagnostics</code>, <code>ops-broker-graylog-diagnostics</code>, <code>ollama-identity</code> (Ollama\'s own <code>/usr/share/ollama/.ollama/id_ed25519</code>) #private_key, #public_key; <code>wazuh-bridge</code> #username, #password, #codex_token, #bridge_token; <code>ollama-cloud</code> #api_key, #api_base_url (Open WebUI connection, see 40). <b>Drift fixed on the live host 2026-11-24 (OP #1076):</b> preload list is <code>gemma4:e4b</code> only (52.3); the 80/443 ufw rules are gone (51.5); the wazuh-bridge unit no longer says "Read-only" (55.2); the fixed gb10 exporter is saved in <code>configs/ollama1/</code> (52.5); <code>veeam-vbr-mcp.service</code> exists and is enabled (55.4 step 5); <code>open-webui-backup.timer</code> is disabled (50). Changed files on the host keep a <code>.pre-1076</code> copy.')
end()
