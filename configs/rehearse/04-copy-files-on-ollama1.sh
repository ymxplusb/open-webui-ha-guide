#!/usr/bin/env bash
# Run as claude_admin on ollama-1. Source is read-only; destinations are rehearsal VMs.
set -euo pipefail
if [[ "${1:-}" != '--confirm-rehearsal-copy' ]]; then
  echo 'Require --confirm-rehearsal-copy' >&2; exit 2
fi
db=10.1.0.168
jar=graylog-plugin-enterprise-7.2.2.jar
src_jar=/srv/reverse-engineering/samples/$jar
if [[ -z "${SSH_AUTH_SOCK:-}" ]]; then
  echo 'Forwarded SSH agent required; do not copy the private key to ollama-1' >&2; exit 2
fi
# Destination directories must already be provisioned and the NFS export mounted on both apps.
sudo -n tar -C /var/lib/open-webui/uploads -cf - . |
  ssh -T -o BatchMode=yes -o StrictHostKeyChecking=yes "claude_admin@$db" \
    'sudo -n tar -C /srv/owui-uploads -xf -'
# The NFS export uses all_squash, anonuid/anongid 10055. Fix ownership on the
# server's local filesystem after extraction, before clients read the files.
ssh -n -o BatchMode=yes -o StrictHostKeyChecking=yes "claude_admin@$db" \
  'sudo -n chown -R 10055:10055 /srv/owui-uploads'
src_upload_hash=$(sudo -n sh -c 'cd /var/lib/open-webui/uploads && find . -type f -print0 | sort -z | xargs -0 sha256sum | sha256sum' | cut -d' ' -f1)
dst_upload_hash=$(ssh -n -o BatchMode=yes -o StrictHostKeyChecking=yes "claude_admin@$db" \
  "sudo -n sh -c 'cd /srv/owui-uploads && find . -type f -print0 | sort -z | xargs -0 sha256sum | sha256sum'" | cut -d' ' -f1)
if [[ "$src_upload_hash" != "$dst_upload_hash" ]]; then
  echo 'Upload manifest checksum mismatch' >&2; exit 1
fi
src_hash=$(sudo -n sha256sum "$src_jar" | cut -d' ' -f1)
for app in 10.1.0.166 10.1.0.167; do
  sudo -n cat "$src_jar" |
    ssh -T -o BatchMode=yes -o StrictHostKeyChecking=yes "claude_admin@$app" \
      "sudo -n install -m 0444 /dev/stdin /srv/owui-samples/jar-samples/$jar"
  dst_hash=$(ssh -n -o BatchMode=yes -o StrictHostKeyChecking=yes "claude_admin@$app" \
    "sudo -n sha256sum /srv/owui-samples/jar-samples/$jar" | cut -d' ' -f1)
  if [[ "$src_hash" != "$dst_hash" ]]; then
    echo "Jar checksum mismatch on $app" >&2; exit 1
  fi
done
echo 'Uploads copied to owui-db NFS directory; jar copied and SHA-256 checked on both apps'
