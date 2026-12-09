# Ops-broker relay v2 + cutover step C3 (OP #1055) - supersedes ops-relay-ollama1.md (v1)

## Why v2 (found in P2, 2026-11-24 04:21-04:28 UTC)
v1 (chrooted `ssh -L` unix-socket forward) **cannot work**:
1. A per-key `permitopen=` turns on OpenSSH's permit list, and unix-socket targets are checked against it too, so every path
   is denied (`Received request to connect to path ..., but the request was denied`).
2. Without permitopen it is still denied: `AllowTcpForwarding no` disables ALL local forwarding, unix sockets included
   (OpenSSH session setup: `channel_disable_admin(FORWARD_LOCAL)`). Allowing TCP forwarding would expose .44's
   unauthenticated loopback services (JADX :8650) to the relay account. Rejected.
v2: **no forwarding at all**. `DisableForwarding yes`, keys `restrict,from=<node>`, and a fixed `ForceCommand` bridge that pipes
the SSH session's stdio to the broker socket. The client cannot choose the target. The broker protocol is one JSON line in,
one JSON line out, then close, so the nodes run one SSH session per request: a systemd socket unit with `Accept=yes`.

## Installed in P2 (prep; the live socket was NOT moved)
| Host | What |
|---|---|
| .44 | user `owui-ops-relay` (system, shell **/bin/sh**: sshd runs ForceCommand via the login shell; nologin refuses it), `/srv/owui-ops-relay` root 755, `/srv/owui-ops-relay/run` root:owui-ops-relay 750 |
| .44 | `/usr/local/libexec/owui-ops-bridge.py` 0755 (fixed path `/srv/owui-ops-relay/run/broker.sock`; SSH_ORIGINAL_COMMAND ignored) |
| .44 | `/etc/ssh/sshd_config.d/61-owui-ops-relay.conf` (= `61-owui-ops-relay.v2.conf`): Match User, publickey only, PermitTTY no, DisableForwarding yes, ForceCommand bridge |
| .44 | `/etc/ssh/authorized_keys.d/owui-ops-relay`: 2 lines `restrict,from="<node ip>",command="<bridge>" ecdsa-sha2-nistp384 ...` (owui-a `SHA256:FZyQ3puz…`, owui-b `SHA256:CXn9lF0c…`) |
| .44 | staged, NOT installed: `/root/owui-ops-relay-1055/10-relay.conf` (socket drop-in). Backups of v1 files in the same dir |
| a, b | user `owui-ops-relay`, `/var/lib/owui-ops-relay/.ssh/id_ecdsa` (P-384, generated on the node, never left it), `known_hosts` pinned to .44 ECDSA `SHA256:VOCKQsWQ…` + ED25519 `SHA256:6b+aYwzq…` |
| a, b | `/etc/systemd/system/owui-ops-relay.socket` + `owui-ops-relay@.service`: **disabled, inactive** (v1 `owui-ops-relay.service` moved to `/root/owui-ops-relay-1055/`) |

Proven in P2 (test broker at the future path, removed afterwards):
- From a and b, a request through the bridge returns the broker's reply (about 550 ms).
- A client-chosen command is ignored.
- A `-L` unix-socket forward is refused ("refused streamlocal port forward").
- A `-L` TCP forward to .44:8650 is refused ("administratively prohibited").
- The relay account without the pinned key is refused (publickey).
- Through the node socket unit (`/run/owui-ops-relay/broker.sock`) the reply comes back.

## C3 (during the outage, after C2 stopped the old Open WebUI)
On .44, as root:
```
install -d -m 0755 /etc/systemd/system/openwebui-ops-broker.socket.d
install -m 0644 /root/owui-ops-relay-1055/10-relay.conf /etc/systemd/system/openwebui-ops-broker.socket.d/10-relay.conf
systemctl daemon-reload
systemctl stop openwebui-ops-broker.service openwebui-ops-broker.socket
test ! -e /srv/owui-ops-relay/run/broker.sock || echo "STALE SOCKET - inspect before continuing"
systemctl start openwebui-ops-broker.socket
systemctl show openwebui-ops-broker.socket -p Listen --value      # -> /srv/owui-ops-relay/run/broker.sock (Stream)
ls -l /srv/owui-ops-relay/run/broker.sock                          # -> srw-rw---- root owui-ops-relay
```
On owui-a, then owui-b:
```
systemctl enable --now owui-ops-relay.socket
ls -l /run/owui-ops-relay/broker.sock                              # srw------- root root
python3 -I -c 'import socket,json;s=socket.socket(socket.AF_UNIX);s.settimeout(55);s.connect("/run/owui-ops-relay/broker.sock");s.sendall(b"{\"action\":\"diagnostic\",\"host\":\"ollama1\",\"check\":\"uptime\"}\n");print(s.recv(4096).decode()[:200])'
docker exec open-webui ls -l /app/backend/data/ops-socket/broker.sock   # once Open WebUI runs (C4)
```
Expect a JSON reply carrying uptime from ollama-1, not `{"error": ...}`. The real Tool test is the "Systems Admin SSH tool" item in C6.

## Rollback of C3
.44: `rm /etc/systemd/system/openwebui-ops-broker.socket.d/10-relay.conf; systemctl daemon-reload; systemctl stop openwebui-ops-broker.service openwebui-ops-broker.socket; systemctl start openwebui-ops-broker.socket`
(back on `/var/lib/open-webui/ops-socket/broker.sock` for the old install). Nodes: `systemctl disable --now owui-ops-relay.socket`.
