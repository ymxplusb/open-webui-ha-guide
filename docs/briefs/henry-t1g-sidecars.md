# Brief: map every service Open WebUI uses on ollama-1 (Henry t1g)

Read 00-COMMON.md in this folder first and obey it.

Goal: when Open WebUI moves to owui-a/owui-b, every tool/MCP server, Ollama and helper on ollama-1 (.202.44) must be reachable from those two VMs over the network. Produce the exact list of what must change on ollama-1 for that.

For EACH of these (and anything else Open WebUI talks to on .44):
ollama, burp-mcp-bridge, burp-mcp-tunnel, ghidra-headless-mcp, jadx-headless-mcp, openwebui-wazuh-bridge, veeam-vbr-mcp (container), openwebui-coding-terminal (container), openwebui-antigravity (+ -egress), openwebui-ops-broker, openwebui-ops-sshd, gb10-ai-exporter.

Report a table: service | unit/container | listen address:port (from `ss -ltnp`) | how Open WebUI references it (URL as stored in Open WebUI config: tool servers / connections / functions / env) | auth today (none / bearer / key header — name only) | what must change to serve owui-a+owui-b (rebind address, ufw rule, auth to add) | risk.

How to find Open WebUI's references: env file var NAMES in /etc/open-webui/open-webui.env (names only), the systemd unit /etc/systemd/system/open-webui.service (mounts, sockets, --network host), and the stored config via `sudo -n docker exec open-webui python3 -c` reading the `config` table JSON keys for tool_server.connections, openai/ollama base urls, terminal / code execution settings (print URLs and auth TYPE only, never keys).

Special focus:
- ops-broker uses a unix socket at /var/lib/open-webui/ops-socket. Explain how Open WebUI uses it (which Function/Tool, which file, which protocol) and propose how it could serve two remote Open WebUI servers (e.g. TCP+mTLS, SSH forward, or keep it local with stated loss).
- Anything mounted into the open-webui container from the host (bind mounts beyond the data dir, CA bundles, docker socket).
- Any Functions/Tools inside Open WebUI that hardcode 127.0.0.1/localhost.

Deliverable: C:\Users\labadmin\Scripts\owui-ha\out\henry-sidecars.md
