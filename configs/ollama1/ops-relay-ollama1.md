# SUPERSEDED 2026-11-24 by ops-relay-v2-C3-runbook.md (v1 chrooted -L forward cannot work: OpenSSH denies unix-socket forwards under AllowTcpForwarding no / permitopen). Kept for history.

# ollama-1 side of the ops-broker relay  (OP #1055 DRAFT, NOT APPLIED)

Model: the burp-mcp-tunnel pattern (ssh -N forward under systemd), in the other direction. owui-a and owui-b each
open an SSH session to .44 and forward a **unix socket** to the broker's socket. The broker, its SSH keys
and the /srv/openwebui-workspace staging area all stay on .44.

## 1. User
```
useradd --system --home-dir /nonexistent --no-create-home --shell /usr/sbin/nologin owui-ops-relay
```

## 2. Move the broker socket inside a chroot the relay user can see
`/etc/systemd/system/openwebui-ops-broker.socket.d/10-relay.conf`
```
[Socket]
ListenStream=
ListenStream=/srv/owui-ops-relay/run/broker.sock
SocketUser=root
SocketGroup=owui-ops-relay
SocketMode=0660
DirectoryMode=0750
```
Directories (ChrootDirectory requires root-owned, not group/world-writable, all the way up):
```
install -d -o root -g root           -m 0755 /srv/owui-ops-relay
install -d -o root -g owui-ops-relay -m 0750 /srv/owui-ops-relay/run
```
- broker.py is unaffected: it serves the socket-activated fd 3 and never binds the path itself (verified: `socket.socket(fileno=3)`).
- **Cutover ordering:** the socket can only be at one path, because broker.py uses fd 3 only. Flip it when Open WebUI on .44 stops. Before then the old path `/var/lib/open-webui/ops-socket/broker.sock` keeps serving the old instance.

## 3. sshd restriction
`/etc/ssh/sshd_config.d/61-owui-ops-relay.conf` (same layout as the existing 60-codex-sweep.conf)
```
# Open WebUI ops-broker relay (OP #1055): unix-socket -L to the broker only. No shell, no TCP, no agent.
Match User owui-ops-relay
    AuthorizedKeysFile /etc/ssh/authorized_keys.d/%u
    AuthenticationMethods publickey
    PasswordAuthentication no
    KbdInteractiveAuthentication no
    PermitTTY no
    AllowTcpForwarding no
    AllowAgentForwarding no
    X11Forwarding no
    PermitTunnel no
    AllowStreamLocalForwarding local
    ChrootDirectory /srv/owui-ops-relay
    ForceCommand /usr/sbin/nologin
```
Why a chroot: OpenSSH has **no per-key or per-user allowlist for unix-socket targets**. `permitopen` and `PermitOpen` cover TCP only. Without the chroot, the relay user could forward to any socket it may connect to, such as the D-Bus system bus. With `ChrootDirectory`, the post-auth process that opens the socket sees only `/srv/owui-ops-relay`, so `/run/broker.sock` is the only reachable socket. **[I] must be proven on .44 before go-live:** try `-L …:/run/dbus/system_bus_socket` and expect it to fail. Validate with `sshd -t` before any reload.

## 4. authorized_keys
`/etc/ssh/authorized_keys.d/owui-ops-relay` (root:root 0644). One key per node, each pinned to its own source IP:
```
from="OWUI_A_IP",no-pty,no-agent-forwarding,no-X11-forwarding,no-user-rc,permitopen="127.0.0.1:1",permitlisten="127.0.0.1:1",command="/usr/sbin/nologin" ecdsa-sha2-nistp384 AAAA...OWUI_A_PUBKEY... owui-ops-relay@owui-a
from="OWUI_B_IP",no-pty,no-agent-forwarding,no-X11-forwarding,no-user-rc,permitopen="127.0.0.1:1",permitlisten="127.0.0.1:1",command="/usr/sbin/nologin" ecdsa-sha2-nistp384 AAAA...OWUI_B_PUBKEY... owui-ops-relay@owui-b
```
- `restrict` is deliberately **not** used: it sets `no-port-forwarding`, which also kills the streamlocal forward we need.
- `permitopen` and `permitlisten` point at a dead loopback port, as defence in depth. `AllowTcpForwarding no` in the Match block already blocks TCP; neither option can restrict unix sockets (see §3).
- ECDSA P-384 rather than Ed25519, so the same key type works if owui-a/b are built FIPS (FIPS Ubuntu refuses Ed25519).
- Private keys: Vault (PROPOSED) `kv/openwebui/ops-relay/owui-a` and `kv/openwebui/ops-relay/owui-b`. The public halves go here.

## 5. Unchanged on .44
openwebui-ops-broker.service (its `IPAddressAllow` stays localhost + .12 + .76), openwebui-ops-sshd (127.0.0.1:22270), and the broker keys in /var/lib/openwebui-ops-broker.
