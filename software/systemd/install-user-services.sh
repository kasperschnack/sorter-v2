#!/usr/bin/env bash
# Install the development services without administrator privileges.
set -euo pipefail

SOFTWARE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
UNIT_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
for binary in python3 uv pnpm node systemctl systemd-analyze loginctl; do
    command -v "$binary" >/dev/null || { echo "Missing dependency: $binary" >&2; exit 1; }
done
for required in .env sorter/backend/.venv/bin/python sorter/frontend/node_modules; do
    [[ -e "$SOFTWARE_DIR/$required" ]] || {
        echo "Missing $required; run ./install.sh first." >&2
        exit 1
    }
done

STAGING_DIR="$(mktemp -d)"
trap 'rm -rf "$STAGING_DIR"' EXIT
python3 - "$SOFTWARE_DIR" "$STAGING_DIR" <<'PY'
from pathlib import Path
import re
import shlex
import shutil
import sys

root, staging = map(Path, sys.argv[1:])
replacements = {
    '__UV_BIN__': shutil.which('uv'),
    '__PNPM_BIN__': shutil.which('pnpm'),
}
# Quote paths in systemd command lines and escape systemd specifiers.
def unit_quote(value):
    return '"' + value.replace('\\', '\\\\').replace('"', '\\"').replace('%', '%%') + '"'

for name in ('sorter-backend-dev.service', 'sorter-ui-dev.service'):
    lines = (root / 'systemd' / name).read_text().splitlines()
    lines = [line for line in lines if not line.startswith(('#', 'User=', 'Environment=PATH='))]
    text = '\n'.join(lines) + '\n'
    # Replace the shell wrapper with a script so checkout paths are shell-quoted.
    backend_command = (
        'set -a; source ' + shlex.quote(str(root / '.env'))
        + '; export SORTER_API_HOST=0.0.0.0 BACKEND_SUPERVISOR_HOST=0.0.0.0; exec '
        + shlex.quote(shutil.which('uv')) + ' run --no-sync python supervisor.py'
    )
    if name == 'sorter-backend-dev.service':
        text = '\n'.join(
            'ExecStart=/bin/bash -c ' + unit_quote(backend_command)
            if line.startswith('ExecStart=') else line
            for line in text.splitlines()
        ) + '\n'
    text = re.sub(
        r'__SOFTWARE_DIR__(/[^\s"]*)?',
        lambda match: unit_quote(str(root) + (match.group(1) or '')),
        text,
    )
    for token, value in replacements.items():
        text = text.replace(token, unit_quote(value))
    text = re.sub(
        r'^WorkingDirectory=.*$',
        lambda match: 'WorkingDirectory=' + str(root / 'sorter' / ('backend' if name.startswith('sorter-backend') else 'frontend')).replace('%', '%%'),
        text,
        flags=re.MULTILINE,
    )
    text = text.replace('WantedBy=multi-user.target', 'WantedBy=default.target')
    text = text.replace('Restart=on-failure', 'Restart=always')
    text = text.replace('--port 80 ', '--port 5173 ')
    binary_dirs = list(dict.fromkeys(str(Path(shutil.which(binary)).parent) for binary in ('node', 'pnpm', 'uv')))
    service_path = ':'.join(binary_dirs + ['/usr/local/bin', '/usr/bin', '/bin'])
    text = text.replace('[Service]\n', '[Service]\nEnvironment=' + unit_quote('PATH=' + service_path) + '\n')
    (staging / name).write_text(text)
PY

systemd-analyze --user verify "$STAGING_DIR/"*.service
install -d "$UNIT_DIR"
install -m 644 "$STAGING_DIR/"*.service "$UNIT_DIR/"
systemctl --user daemon-reload
systemctl --user enable sorter-backend-dev.service sorter-ui-dev.service
# Apply updated unit definitions when re-running the installer.
systemctl --user restart sorter-backend-dev.service sorter-ui-dev.service
loginctl enable-linger "$(id -un)"
echo "Services enabled; frontend: http://localhost:5173"
systemctl --user --no-pager status sorter-backend-dev.service sorter-ui-dev.service
