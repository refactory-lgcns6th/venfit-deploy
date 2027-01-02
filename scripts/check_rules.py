#!/usr/bin/env python3
"""업무 파드 규칙 검사(작업 지시 v6). scripts/check.sh 5단계에서 렌더 결과 폴더를 받아 돈다.

업무 네임스페이스(venfit-app, venfit-erp, venfit-agent, venfit-crawl)의 워크로드마다
  1. priorityClassName: venfit-business
  2. 파드 라벨 venfit.io/tier: business (Jenkins가 이 노드를 피한다)
  3. 모든 컨테이너에 requests(cpu, memory)와 limits(memory)
  4. 2개 이상 돌리면 topology.kubernetes.io/zone 기준 topologySpreadConstraints
  5. 2개 이상 돌리면 같은 파드를 고르는 PodDisruptionBudget
  7. 모든 컨테이너 이미지를 다이제스트(@sha256:)로 지정(태그 배포 금지)
렌더 결과의 NetworkPolicy마다
  8. 무언가를 여는 정책은 격리 라벨(venfit.io/quarantine)이 있는 파드를 뺀다. 하나라도 빠뜨리면 격리한 파드에 그 통신이 남는다
렌더 결과 전체와 argocd/ 에서
  6. Anthropic API 키 환경 변수 없음, LLM_PROVIDER 는 bedrock 만(EKS는 Bedrock만)

사용: check_rules.py <렌더 결과 폴더> [argocd 폴더]
"""
import glob
import os
import sys

import yaml

BUSINESS_NS = {"venfit-app", "venfit-erp", "venfit-agent", "venfit-crawl"}
WORKLOADS = {"Deployment", "StatefulSet", "DaemonSet", "Job", "CronJob", "Rollout"}
ZONE = "topology.kubernetes.io/zone"
QUARANTINE = {"key": "venfit.io/quarantine", "operator": "DoesNotExist"}
FORBIDDEN_ENV = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_API_KEY")


def load(paths):
    docs = []
    for p in paths:
        with open(p, encoding="utf-8") as f:
            for d in yaml.safe_load_all(f):
                if isinstance(d, dict) and d.get("kind"):
                    docs.append((p, d))
    return docs


def pod_template(d):
    spec = d.get("spec", {})
    if d["kind"] == "CronJob":
        return spec.get("jobTemplate", {}).get("spec", {}).get("template", {})
    return spec.get("template", {})


def walk_env(obj):
    """모든 env 항목(name, value)을 찾는다(Helm values 안도 포함)."""
    if isinstance(obj, dict):
        if "name" in obj and isinstance(obj.get("name"), str) and ("value" in obj or "valueFrom" in obj):
            yield obj["name"], obj.get("value")
        for v in obj.values():
            yield from walk_env(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from walk_env(v)


def main():
    out_dir = sys.argv[1]
    argocd_dir = sys.argv[2] if len(sys.argv) > 2 else None
    rendered = load(sorted(glob.glob(os.path.join(out_dir, "*.yaml"))))
    extra = load(sorted(glob.glob(os.path.join(argocd_dir, "**", "*.yaml"), recursive=True))) if argocd_dir else []
    errors = []
    checked = 0

    pdbs = [d for _, d in rendered if d["kind"] == "PodDisruptionBudget"]

    for path, d in rendered:
        if d["kind"] not in WORKLOADS:
            continue
        ns = d.get("metadata", {}).get("namespace")
        name = f'{d["kind"]}/{d["metadata"].get("name")} ({ns})'
        if ns not in BUSINESS_NS:
            continue
        checked += 1
        tpl = pod_template(d)
        spec = tpl.get("spec", {})
        labels = tpl.get("metadata", {}).get("labels", {}) or {}

        if spec.get("priorityClassName") != "venfit-business":
            errors.append(f"{name}: priorityClassName이 venfit-business가 아니다")
        if labels.get("venfit.io/tier") != "business":
            errors.append(f"{name}: 파드 라벨 venfit.io/tier: business가 없다")
        for c in spec.get("containers", []) + spec.get("initContainers", []):
            r = c.get("resources", {}) or {}
            req, lim = r.get("requests", {}) or {}, r.get("limits", {}) or {}
            if not ("cpu" in req and "memory" in req and "memory" in lim):
                errors.append(f"{name}: 컨테이너 {c.get('name')}에 requests(cpu, memory)와 limits(memory)를 단다")
            if "@sha256:" not in str(c.get("image", "")):
                errors.append(f"{name}: 컨테이너 {c.get('name')} 이미지를 다이제스트(@sha256:)로 지정한다. kustomization.yaml images[].digest")

        replicas = d.get("spec", {}).get("replicas", 1) if d["kind"] in ("Deployment", "StatefulSet", "Rollout") else 1
        if replicas >= 2:
            keys = [t.get("topologyKey") for t in spec.get("topologySpreadConstraints", []) or []]
            if ZONE not in keys:
                errors.append(f"{name}: {replicas}개를 돌리면 {ZONE} 기준 topologySpreadConstraints로 영역에 나눈다")
            covered = False
            for p in pdbs:
                if p.get("metadata", {}).get("namespace") != ns:
                    continue
                sel = (p.get("spec", {}).get("selector", {}) or {}).get("matchLabels", {}) or {}
                if sel and all(labels.get(k) == v for k, v in sel.items()):
                    covered = True
            if not covered:
                errors.append(f"{name}: {replicas}개를 돌리면 같은 파드를 고르는 PodDisruptionBudget을 둔다")

    for _, d in rendered:
        if d["kind"] != "NetworkPolicy":
            continue
        spec = d["spec"]
        if (spec.get("ingress") or spec.get("egress")) and QUARANTINE not in spec["podSelector"].get("matchExpressions", []):
            errors.append(f'NetworkPolicy/{d["metadata"]["name"]} ({d["metadata"].get("namespace")}): podSelector에서 venfit.io/quarantine 라벨이 있는 파드를 뺀다(DoesNotExist)')

    for path, d in rendered + extra:
        for env_name, value in walk_env(d):
            if env_name.upper() in FORBIDDEN_ENV:
                errors.append(f"{path}: {env_name} 환경 변수가 있다. EKS는 Bedrock만 쓴다(API 키를 넣지 않는다)")
            if env_name == "LLM_PROVIDER" and value not in (None, "bedrock"):
                errors.append(f"{path}: LLM_PROVIDER={value}. EKS에서는 bedrock만 쓴다")

    print(f"업무 워크로드 {checked}개 검사")
    for e in errors:
        print("규칙 위반:", e)
    if not errors:
        print("위반 없음")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
