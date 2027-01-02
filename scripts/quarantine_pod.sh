#!/usr/bin/env bash
# 감염이 의심되는 파드의 통신을 끊는다. 파드와 메모리는 그대로 남는다(README "파드 격리").
#   사용: scripts/quarantine_pod.sh <네임스페이스> <파드>
#
# 네트워크 정책으로 하지 않는 이유: EKS(VPC CNI)는 이름의 마지막 하이픈 앞부분이 같은 파드에 정책을 함께 적용해서
# 파드 하나만 막을 수 없다. 그래서 그 파드 안의 경로를 지운다. 이미 열린 연결도 끊긴다.
# 파드가 떠 있는 노드로 가는 경로만 남긴다. 지우면 상태 확인(livenessProbe)이 실패해 컨테이너가 다시 시작되고 메모리가 사라진다.
set -euo pipefail
cd "$(dirname "$0")"

[ $# -eq 2 ] || { echo "사용: scripts/quarantine_pod.sh <네임스페이스> <파드>" >&2; exit 2; }
ns=$1 pod=$2 name="quarantine-$(date +%H%M%S)"
echo "클러스터: $(kubectl config current-context)"

read -r host_ip host_net < <(kubectl -n "$ns" get pod "$pod" -o jsonpath='{.status.hostIP} {.spec.hostNetwork}{"\n"}')
# 노드의 네트워크를 그대로 쓰는 파드에서 경로를 지우면 노드 전체가 끊긴다
[ "${host_net:-}" != true ] || { echo "hostNetwork 파드는 이 방법으로 격리할 수 없음(노드 전체가 끊김)" >&2; exit 1; }
[ -n "${host_ip:-}" ] || { echo "파드가 노드에 떠 있지 않음" >&2; exit 1; }

# $1은 임시 컨테이너 안에서 쓴다
# shellcheck disable=SC2016
cut='
echo "-- 끊기 전 연결"; netstat -tn
gw=$(ip route show default | sed -n "s/.* via \([^ ]*\).*/\1/p")
ip route add "$1/32" via "$gw" dev eth0
ip route del default
echo "-- 남은 경로"; ip route
ip route | grep -q "^$1 " && ! ip route | grep -q "^default" && echo QUARANTINED
'
kubectl -n "$ns" debug "$pod" --image=public.ecr.aws/docker/library/busybox:1.38.0@sha256:850f8d5ddea5167d5818f023fbbf809d9dcffc9d3c844e597e26b27b401ab7d5 -c "$name" \
  --profile=netadmin --custom=quarantine-container.json -- sh -c "$cut" sh "$host_ip" >/dev/null

for _ in $(seq 30); do
  [ -z "$(kubectl -n "$ns" get pod "$pod" -o jsonpath="{.status.ephemeralContainerStatuses[?(@.name=='$name')].state.terminated.reason}")" ] || break
  sleep 2
done
log=$(kubectl -n "$ns" logs "$pod" -c "$name" 2>/dev/null || true)
echo "$log"
case $log in
  *QUARANTINED*) echo "격리함: $ns/$pod" ;;
  *) echo "격리하지 못함. kubectl -n $ns describe pod $pod 로 확인" >&2; exit 1 ;;
esac
