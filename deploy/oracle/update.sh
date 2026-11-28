#!/usr/bin/env bash
# Pull the latest main and restart:   bash /opt/gehoert/deploy/oracle/update.sh
set -euo pipefail
cd /opt/gehoert
git pull --ff-only
backend/.venv/bin/pip install -q -r backend/requirements.txt -r backend/requirements-privacy.txt
(cd frontend && npm ci --no-audit --no-fund && npm run build)
sudo systemctl restart gehoert
sleep 3 && systemctl is-active gehoert && echo "Updated to $(git log --oneline -1)"
