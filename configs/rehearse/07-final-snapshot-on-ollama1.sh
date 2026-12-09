#!/usr/bin/env bash
# Cutover only: freeze old CHAT ingress, snapshot inside live container, then stop app.
# Run as claude_admin on ollama-1 in the approved cutover window.
# P5 FIX (2026-11-24, seat t1y): the draft stopped nginx ENTIRELY. Since Phase 2 the same nginx also serves the
# owui-sidecars :8443 ingress the NEW nodes depend on (Ollama slot 0, 8 sidecars, terminals). So freeze ONLY the
# chat vhosts (chat, chat-public): remove their sites-enabled symlinks + reload. :8443 keeps serving.
set -euo pipefail
if [[ "${1:-}" != '--confirm-final-cutover' ]]; then
  echo 'Require --confirm-final-cutover' >&2; exit 2
fi
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
if [[ ! -x "$here/01-snapshot-on-ollama1.sh" ]]; then
  echo '01-snapshot-on-ollama1.sh must be staged beside this script and executable' >&2; exit 2
fi
sudo -n systemctl is-active --quiet nginx || { echo 'Old nginx is not active; inspect ingress state before cutover' >&2; exit 1; }
sudo -n systemctl is-active --quiet open-webui || { echo 'Old Open WebUI is not active; snapshot requires the running container' >&2; exit 1; }
for v in chat chat-public; do
  [[ -L /etc/nginx/sites-enabled/$v ]] || { echo "sites-enabled/$v missing; inspect before cutover" >&2; exit 1; }
done
restore_chat() {
  sudo -n ln -sfn /etc/nginx/sites-available/chat /etc/nginx/sites-enabled/chat
  sudo -n ln -sfn /etc/nginx/sites-available/chat-public /etc/nginx/sites-enabled/chat-public
  sudo -n nginx -t && sudo -n systemctl reload nginx
}
sudo -n rm -f /etc/nginx/sites-enabled/chat /etc/nginx/sites-enabled/chat-public
if ! sudo -n nginx -t 2>/dev/null; then echo 'nginx -t failed after removing chat vhosts; restoring' >&2; restore_chat; exit 1; fi
sudo -n systemctl reload nginx; sleep 2
if curl -sk -m 3 -o /dev/null --resolve chat.int.example.internal:443:127.0.0.1 https://chat.int.example.internal/health; then
  echo 'chat.int still answering on .44 after reload; restoring and refusing snapshot' >&2; restore_chat; exit 1
fi
sudo -n ss -ltn | grep -q '10.1.0.44:8443 ' || { echo ':8443 sidecar ingress NOT listening after reload; restoring' >&2; restore_chat; exit 1; }
echo 'Old chat vhosts disabled (nginx reloaded, :8443 sidecar ingress still listening); old chat ingress frozen'
if ! "$here/01-snapshot-on-ollama1.sh" --final; then
  echo 'Final snapshot failed; restoring old chat vhosts while Open WebUI still runs' >&2
  restore_chat; exit 1
fi
# Keep the chat vhosts disabled from here. A failure to stop the app requires operator action.
sudo -n systemctl stop open-webui
if sudo -n systemctl is-active --quiet open-webui; then
  echo 'Old Open WebUI did not stop; keep chat vhosts disabled and inspect before continuing' >&2; exit 1
fi
echo 'Final snapshot staged; old chat vhosts disabled and old Open WebUI stopped; nginx (:8443) still running'
# ROLLBACK: sudo ln -s /etc/nginx/sites-available/chat{,-public} /etc/nginx/sites-enabled/ ; sudo nginx -t && sudo systemctl reload nginx ; sudo systemctl start open-webui
