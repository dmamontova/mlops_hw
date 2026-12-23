#!/usr/bin/env bash
set -euo pipefail
ns=hw2-check
k() { kubectl -n "$ns" "$@"; }
kubectl create namespace "$ns"
k apply -f k8s/
k wait --for=condition=complete job/model-download --timeout=240s
k rollout status deployment/inference --timeout=300s
k rollout status deployment/inference-features --timeout=180s
base_image=$(k get deployment inference -o jsonpath='{.spec.template.spec.containers[0].image}')
rollout_image=$(k get configmap inference-config -o jsonpath='{.data.UPDATE_IMAGE}')
test -n "$rollout_image"
test "$rollout_image" = "$(awk '$1 == "updateImage:" {print $2; exit}' check.yaml)"
db_case=$(k get configmap inference-config -o jsonpath='{.data.db\.json}')
k run checker --image="$base_image" --restart=Never --command -- python -c 'import time; time.sleep(3600)'
k wait --for=condition=Ready pod/checker --timeout=180s
k cp hw2/check_cluster.py checker:/tmp/check_cluster.py
check() {
  # Deployment availability can precede Service endpoint propagation.
  for attempt in $(seq 1 6); do
    if k exec checker -- python /tmp/check_cluster.py "$@"; then return 0; fi
    echo "Check $*: attempt $attempt failed"
    if [ "$attempt" -lt 6 ]; then sleep 3; fi
  done
  return 1
}
ready_ips() {
  k get pods -l app=inference -o json | python3 -c '
import json, sys
pods = json.load(sys.stdin)["items"]
active = [p for p in pods if not p["metadata"].get("deletionTimestamp")]
ips = [p["status"]["podIP"] for p in active
       if p["status"].get("podIP") and any(c["type"] == "Ready" and c["status"] == "True"
       for c in p["status"].get("conditions", []))]
if len(active) != 2 or len(ips) != 2 or len(active) != len(pods):
    sys.exit(1)
print(" ".join(ips))'
}
check_release() {
  local name=$1 version=$2 ip ips="" attempt
  # rollout status can complete while old Pods are still terminating.
  for attempt in $(seq 1 60); do
    if ips=$(ready_ips); then break; fi
    sleep 2
  done
  test -n "$ips"
  echo "Current Ready Pod IPs: $ips"
  check service "$name" "$version"
  for ip in $ips; do
    check service "$name" "$version" "$ip"
  done
}
check service house-price 1
test "$(k get deployment inference -o jsonpath='{.status.readyReplicas}')" = 2
k port-forward svc/inference 8000:8000 > /tmp/hw2-port-forward.log 2>&1 &
forward_pid=$!
trap 'kill "$forward_pid" 2>/dev/null || true' EXIT
for i in $(seq 1 30); do
  if curl -fsS http://127.0.0.1:8000/v2/health/ready >/dev/null 2>&1; then break; fi
  sleep 1
done
python hw2/check_cluster.py service house-price 1 127.0.0.1
kill "$forward_pid"
wait "$forward_pid" || true
trap - EXIT
check_release house-price 1
echo 'PASS: DNS, metadata and inference on both replicas'
pod=$(k get pods -l app=inference -o jsonpath='{.items[0].metadata.name}')
k delete pod "$pod"
k rollout status deployment/inference --timeout=300s
k wait --for=condition=Ready pod -l app=inference --timeout=180s
check_release house-price 1
test "$(k get job model-download -o jsonpath='{.status.succeeded}')" = 1
echo 'PASS: pod recovery with existing PVC'
k patch configmap inference-config --type merge -p '{"data":{"MODEL_NAME":"renamed-price"}}'
k rollout restart deployment/inference
k rollout status deployment/inference --timeout=300s
check_release renamed-price 1
k patch configmap inference-config --type merge -p '{"data":{"MODEL_NAME":"house-price"}}'
k rollout restart deployment/inference
k rollout status deployment/inference --timeout=300s
k set image deployment/inference inference="$rollout_image"
k rollout status deployment/inference --timeout=300s
check_release house-price 2
k rollout undo deployment/inference
k rollout status deployment/inference --timeout=300s
check_release house-price 1
echo 'PASS: ConfigMap rename, rolling update and rollback'
# Check the initial Redis user before rotating the Secret in this test namespace.
check feature "$db_case" before
# Verify changed credentials instead of relying on the example Secret.
k patch secret inference-db --type merge -p '{"stringData":{"username":"temporary-check","password":"temporary-check-password"}}'
k rollout restart deployment/inference-features deployment/inference
k rollout status deployment/inference-features --timeout=180s
k rollout status deployment/inference --timeout=300s
# Wait for the old replicas to exit before testing the rotated credentials.
check_release house-price 1
check db 5
check feature "$db_case" before
k exec deployment/inference-features -- sh -ec 'REDISCLI_AUTH="$DB_PASSWORD" redis-cli --user "$DB_USER" SET feature:1 "[8,30,6,1,900,2.5,37,-122]"'
check db 8
check feature "$db_case" after
echo 'PASS: database credentials from Secret and changed features'
for i in $(seq 1 60); do
  if k top pods -l app=inference >/dev/null 2>&1; then break; fi
  sleep 5
done
k top pods -l app=inference
# Real inference traffic, no artificial CPU burning inside the service.
k exec checker -- python /tmp/check_cluster.py load > /tmp/hw2-load.log 2>&1 &
load_pid=$!
trap 'kill "$load_pid" 2>/dev/null || true' EXIT
scaled=0
for i in $(seq 1 60); do
  if [ "$(k get deployment inference -o jsonpath='{.status.readyReplicas}')" = 3 ]; then scaled=1; break; fi
  sleep 5
done
test "$scaled" = 1
k get hpa inference
echo 'PASS: HPA scaled to 3 Ready replicas'
# Stop the traffic explicitly by a file flag.
k exec checker -- touch /tmp/stop-load
wait "$load_pid"
cat /tmp/hw2-load.log
grep -Eq 'Successful load requests: [1-9][0-9]*' /tmp/hw2-load.log
scaled=0
for i in $(seq 1 60); do
  if [ "$(k get deployment inference -o jsonpath='{.status.readyReplicas}')" = 2 ] && [ "$(k get deployment inference -o jsonpath='{.spec.replicas}')" = 2 ]; then scaled=1; break; fi
  sleep 5
done
test "$scaled" = 1
check service house-price 1
echo 'PASS: HPA scaled back to 2 Ready replicas'
