#!/usr/bin/env bash
# Install a tightly-scoped passwordless sudo rule so the unprivileged web
# dashboard backend (running as user `unitree`) can restart the Nav2 stack's
# systemd unit — the recovery action behind the "Khôi phục localization"
# button on the 2D Map panel.
#
# WHY: the backend process runs as `unitree` (no root). Restarting the system
# unit `g1-nav-controller.service` requires root, and granting blanket sudo is
# unacceptable. This drops one NOPASSWD entry that allows EXACTLY the single
# restart command and nothing else.
#
# Run ONCE with your own sudo password:
#     sudo bash deploy/install-nav-restart-sudoers.sh
#
# It validates before installing, so a syntax error can never lock you out.
set -euo pipefail

UNITREE_USER="${SUDO_USER:-$(id -un)}"
TRIGGER="g1-nav-controller.service"
CMDLINE="/usr/bin/systemctl restart ${TRIGGER}"

if [[ "${UNITREE_USER}" == "root" ]]; then
  echo "error: run this under a non-root sudo invocation, e.g. 'sudo bash $0'" >&2
  exit 1
fi
if [[ "${EUID}" != "0" ]]; then
  echo "error: must run through sudo so this can write /etc/sudoers.d" >&2
  exit 1
fi

DEST="/etc/sudoers.d/nav-restart-${UNITREE_USER}"

# `systemctl` is a symlink to /bin/systemctl; sudoers needs the real resolved
# path. Normalize it so the NOPASSWD match is exact.
SYSTEMCTL_BIN="$(readlink -f /usr/bin/systemctl)"
CMDLINE_RESOLVED="${SYSTEMCTL_BIN} restart ${TRIGGER}"

TMP="$(mktemp /tmp/nav-restart-sudoers.XXXXXX)"
trap 'rm -f "${TMP}"' EXIT

{
  echo "# Scoped passwordless sudo for the g1 dashboard: restart the Nav2 stack"
  echo "# unit only (drivers/nav2_localization.py restart_service)."
  echo "# Managed by deploy/install-nav-restart-sudoers.sh — re-run to refresh."
  echo "${UNITREE_USER} ALL=(root) NOPASSWD: ${CMDLINE_RESOLVED}"
} > "${TMP}"

chmod 0440 "${TMP}"
# Validate before touching the real location — never risk sudo corruption.
visudo -c -f "${TMP}" || { echo "error: visudo rejected the rule" >&2; exit 1; }
install -o root -g root -m 0440 "${TMP}" "${DEST}"
if visudo -c >/dev/null 2>&1; then
  echo "installed: ${DEST}"
  echo "  line: ${UNITREE_USER} ALL=(root) NOPASSWD: ${CMDLINE_RESOLVED}"
else
  echo "error: post-install visudo check failed; removing invalid file" >&2
  rm -f "${DEST}"
  exit 1
fi

# Optional live check that the rule works non-interactively.
if sudo -n systemctl is-active --quiet "${TRIGGER}"; then
  echo "verified: non-interactive 'sudo -n systemctl restart ${TRIGGER}' is now permitted."
fi
