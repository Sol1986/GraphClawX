#!/usr/bin/env bash

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

SANDBOX="graphclaw-acquire"
IMAGE="graphclaw-acquisition:0.1"

echo "Checking OpenShell gateway..."
openshell sandbox list

echo "Validating security policy..."
openshell policy lint openshell/acquisition/policy.yaml

echo "Building acquisition image..."
docker build -t "$IMAGE" openshell/acquisition/

if openshell sandbox get "$SANDBOX" >/dev/null 2>&1; then
    echo "Sandbox already exists."
    echo "Preserving existing sandbox."
else
    echo "Creating acquisition sandbox..."

    openshell sandbox create \
        --name "$SANDBOX" \
        --from "$IMAGE" \
        --policy "$ROOT/openshell/acquisition/policy.yaml" \
        --no-auto-providers \
        --detach
fi

echo "Preparing workspace..."

openshell sandbox exec "$SANDBOX" \
    --no-tty --no-login-shell -- \
    mkdir -p /sandbox/backend/acquisition /sandbox/downloads

openshell sandbox exec "$SANDBOX" \
    --no-tty --no-login-shell -- \
    touch /sandbox/backend/__init__.py

echo "Uploading acquisition modules..."

for file in \
    __init__.py \
    models.py \
    registry.py \
    downloader.py \
    eia.py \
    sec.py \
    openshell_worker.py
do
    openshell sandbox upload \
        "$SANDBOX" \
        "backend/acquisition/$file" \
        "/sandbox/backend/acquisition/$file"
done

echo "Verifying acquisition runtime..."

openshell sandbox exec "$SANDBOX" \
    --workdir /sandbox \
    --no-tty --no-login-shell -- \
    /opt/acquisition-venv/bin/python \
    -c "import backend.acquisition.openshell_worker; print('Acquisition runtime ready')"

echo "GraphClaw OpenShell setup complete."
