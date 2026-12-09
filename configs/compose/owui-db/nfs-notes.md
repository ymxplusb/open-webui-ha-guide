# owui-db NFS export for Open WebUI uploads (OP #1055, ruling D2: no MinIO)

DRAFT - nothing deployed. [V] = verified 2026-11-23, [G] = design/unchecked.

## Server (owui-db, host packages - not a container)
```
apt install nfs-kernel-server
groupadd -g 10055 owui-uploads && useradd -r -u 10055 -g 10055 -d /nonexistent -s /usr/sbin/nologin owui-uploads   # [G] id 10055 free?
install -d -m 0750 -o owui-uploads -g owui-uploads /srv/owui-uploads
install -m 0644 exports /etc/exports.d/owui-uploads.exports
# NFSv4.2 only: /etc/nfs.conf  [nfsd] vers3=n  vers4.0=n  vers4.1=n  vers4.2=y
systemctl enable --now nfs-server && exportfs -ra && exportfs -v
ufw allow from 10.1.0.166 to any port 2049 proto tcp comment 'owui-a nfs'
ufw allow from 10.1.0.167 to any port 2049 proto tcp comment 'owui-b nfs'
```
v4-only means 2049/tcp is the only port (no rpcbind/mountd to open). [G: rpcbind may still listen on 111; mask rpcbind.socket/rpcbind.service if not needed by anything else.]

## root_squash answer (asked by the coordinator)
Open WebUI's container runs as **uid 0** [V: `.44` Config.User `0:0`, `docker exec open-webui id -u` = 0; Dockerfile v0.13.4 `ARG UID=0`].
**root_squash stays ON - no_root_squash is NOT required.** `all_squash,anonuid=10055,anongid=10055` maps root (and every other uid) to `owui-uploads`, the owner of the export, so root's writes succeed without the server ever trusting a client root. Safe because Open WebUI's LocalStorageProvider never chowns/chmods (storage/provider.py v0.13.4 l.63-103) [V].

## Clients (owui-a, owui-b)
```
apt install nfs-common
install -d -m 0755 /srv/owui-uploads
# /etc/fstab (same line as configs/compose/owui-app/fstab.owui-uploads):
OWUI_DB_IP:/srv/owui-uploads  /srv/owui-uploads  nfs  nfsvers=4.2,hard,proto=tcp,timeo=600,retrans=2,noatime,nosuid,nodev,noexec,_netdev,x-systemd.mount-timeout=30  0  0
mount /srv/owui-uploads && findmnt /srv/owui-uploads
```
Open WebUI then sees it as `/app/backend/data/uploads` (bind in `owui-app/compose.yaml`); the unit `open-webui.service` has `RequiresMountsFor=/srv/owui-uploads` so the container never starts on an empty local directory.

**hard** (ruling): if owui-db is down, upload I/O blocks instead of erroring (no silent writes to a local dir). Postgres and Redis live on the same VM, so owui-db down already stops the app: NFS adds no new failure domain.

## Migration of existing uploads
.44 `/var/lib/open-webui/uploads`: 78 files, 16 MB [V]. Copy with `rsync -a --chown=10055:10055` into `/srv/owui-uploads` during the cutover window (migration seat). File rows in the DB store `UPLOAD_DIR/<name>` paths (`/app/backend/data/uploads/...`) - the container path is unchanged, so no DB rewrite is needed [G: confirm `file.path` values on a migrated copy].

## Backup
`/srv/owui-uploads` must join the owui-db backup set next to the Postgres dump (backup seat).
