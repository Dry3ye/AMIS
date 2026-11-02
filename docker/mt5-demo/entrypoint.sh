#!/bin/sh
# A short root-only staging step reads file-backed Compose secrets without
# making the host files world-readable. The Wine/MT5 processes run as atos.
set -eu
umask 077

if [ "$(id -u)" -ne 0 ]; then
  echo "The demo container requires its secret-staging entrypoint." >&2
  exit 1
fi
if [ "$(findmnt -n -o FSTYPE --mountpoint /run/atos 2>/dev/null || true)" != "tmpfs" ]; then
  echo "A private tmpfs at /run/atos is required." >&2
  exit 1
fi

install -d -m 0700 -o atos -g atos /run/atos /run/atos/secrets
for name in demo_login demo_server investor_password gateway_token; do
  # Set permissions before changing the owner. With only the four staging
  # capabilities in Compose, chmod after chown would require CAP_FOWNER.
  if ! rm -f "/run/atos/secrets/$name" 2>/dev/null ||
     ! install -m 0600 "/run/secrets/$name" "/run/atos/secrets/$name" 2>/dev/null ||
     ! chown atos:atos "/run/atos/secrets/$name" 2>/dev/null; then
    echo "A required demo secret could not be staged." >&2
    exit 1
  fi
done
# The installer is a public broker binary, not a secret. Copy it so the
# unprivileged terminal user can read a host file that itself is mode 0600.
if ! rm -f /home/atos/mt5setup.exe 2>/dev/null ||
   ! install -m 0500 /installer/mt5setup.exe /home/atos/mt5setup.exe 2>/dev/null ||
   ! chown atos:atos /home/atos/mt5setup.exe 2>/dev/null; then
  echo "The XM MT5 installer could not be staged." >&2
  exit 1
fi

# The no-new-privileges container policy prevents regaining root/capabilities.
exec setpriv --reuid=atos --regid=atos --init-groups --no-new-privs /opt/atos/run.sh
