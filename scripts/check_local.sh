#!/usr/bin/env bash
# Run the published image on an unused loopback port and remove only this test container.
set -euo pipefail
cd "$(dirname "$0")/.."
image=${1:-ghcr.io/dmamontova/mlops_hw:latest}
arch=$(docker version --format '{{.Server.Arch}}')
case "$arch" in
  amd64|arm64) ;;
  *) echo "Unsupported Docker architecture: $arch" >&2; exit 1 ;;
esac
docker pull --platform "linux/$arch" "$image"
cid=$(docker run -d --rm --platform "linux/$arch" -p 127.0.0.1::8000 "$image")
cleanup() {
  if [ "$?" -ne 0 ]; then docker logs --tail 20 "$cid" >&2 || true; fi
  docker stop "$cid" >/dev/null 2>&1 || true
}
trap cleanup EXIT
address=$(docker port "$cid" 8000/tcp)
base="http://$address"
echo "Testing linux/$arch at $base"
for i in {1..30}; do
  if curl -fsS --max-time 2 "$base/v2/health/ready" >/dev/null 2>&1; then
    python3 tests/check_http.py "$base"
    exit 0
  fi
  sleep 1
done
echo "Service did not become ready" >&2
exit 1
