# venfit-deploy-v2

사내 설치형 벤핏의 배포 설정(GitOps). 기존 [venfit-deploy](https://github.com/refactory-lgcns6th/venfit-deploy)의 내용을 PR로 나눠 검토받고 승인받으며 옮기는 레포.

- 작업 규칙: [AGENTS.md](AGENTS.md)
- 이관이 끝날 때까지 실제 기준은 기존 레포임

## 기준 레포를 바꿀 때 챙길 것

- `argocd/`의 `repoURL`과 `scripts/open_image_pr.sh`의 레포 이름: 기존 레포를 가리킴
- Jenkins의 GitHub 앱: 새 레포에 PR을 올릴 권한이 필요함
- 바꾸는 순간부터 이 레포의 `main`이 실제로 배포됨. 내용이 기존 레포와 같은지 먼저 비교함
