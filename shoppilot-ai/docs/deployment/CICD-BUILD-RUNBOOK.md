# ShopPilot AI — CI/CD Build Runbook (EC2 Architecture)

**Purpose:** Complete, ordered instructions that reproduce the entire CI/CD setup built on 2026-12-08/09. Usable as a prompt for an AI agent (e.g., opencode) or executed manually. Region: ap-south-1 (Mumbai). Account: 626777122595.

**Agent instructions:** Execute phases in order. Verify every ✅ gate before advancing. Ask the user for decisions only at points marked `ASK`. Never run destructive ops without stating impact.

---

## PREREQUISITES (local machine)

- AWS CLI ≥ 2.32.0 (`aws --version`) — `aws login` for auth (browser flow; `--remote` + paste auth blob when headless)
- kubectl, Terraform ≥1.6 (install to `~/bin`), git
- AWS session export for Terraform (it cannot read `aws login` sessions):
  ```bash
  aws configure export-credentials --profile shopilotai --format env > /tmp/aws-creds.env
  source /tmp/aws-creds.env && export AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY AWS_SESSION_TOKEN && unset AWS_PROFILE
  ```
- Inputs needed from user `ASK`:
  1. GitHub repo URL + fine-grained PAT (repo scope) + git user/email
  2. Desired free-tier instance sizes (defaults used: t3.micro app, t3.micro jenkins, 15–25GB gp3 disks)
  3. Confirmation to create S3 state bucket + DynamoDB lock table

---

## PHASE 1 — Terraform free-tier infrastructure

Files live in `~/shoppilot-aws/terraform/` (modules: vpc, security-groups, iam, ecr, app, jenkins, cloudwatch; environment: `environments/dev`). Key design: **no ALB, no RDS, no ElastiCache, no Secrets Manager, no NAT** — Postgres+pgvector and Redis run as containers on the app node. State: S3 `shoppilot-tfstate-<account>` + DDB `shoppilot-tfstate-lock`.

```bash
# 1. Bootstrap state
aws s3api create-bucket --bucket shoppilot-tfstate-626777122595 --region ap-south-1 \
  --create-bucket-configuration LocationConstraint=ap-south-1
aws s3api put-bucket-versioning --bucket shoppilot-tfstate-626777122595 --versioning-configuration Status=Enabled
aws dynamodb create-table --table-name shoppilot-tfstate-lock \
  --attribute-definitions AttributeName=LockID,AttributeType=S \
  --key-schema AttributeName=LockID,KeyType=HASH --billing-mode PAY_PER_REQUEST --region ap-south-1

# 2. Provider needs env credentials (profile=shopilotai in provider breaks with env export)
# 3. Validate + plan + apply
cd ~/shoppilot-aws/terraform/environments/dev
terraform init -input=false && terraform validate && terraform plan -out=dev.tfplan && terraform apply dev.tfplan
```

**Creates:** VPC (public/private subnets ×2 AZ, IGW, S3 endpoint), 2 EC2 (app t3.micro `i-054f824dcf96ee36d`-equivalent, jenkins t3.micro), 4 ECR repos `shopilot-dev/{backend,worker,frontend,widget}` (immutable, scan-on-push, keep-10 lifecycle), SSM param `/shoppilot/dev/app-config` (auto DB password + APP/JWT/ENCRYPTION secrets generated and appended), CloudWatch log groups (7d), IAM roles w/ SSM+ECR+Secrets perms, security groups (only app :80 public).

**Gate:** `terraform output` shows app_public_ip + jenkins_public_ip. Verify SSM: `aws ssm describe-instance-information` → both Online (wait ~5 min; Ubuntu bootstrap: docker, nodejs 22, uv, trivy, awscli, swap 2–3GB, SSM agent).

**Jenkins install gotchas (learned):** pkg.jenkins.io apt key breaks (`NO_PUBKEY 7198F4B714ABFC68`) → install via WAR + systemd service with **Java 21** (Jenkins 2.5xx requires 21+, not 17):
```bash
# WAR flow (user jenkins, JENKINS_HOME=/home/jenkins/.jenkins — NOT /var/lib/jenkins)
curl -fsSL https://get.jenkins.io/war-stable/latest/jenkins.war -o /opt/jenkins/jenkins.war
# systemd unit: ExecStart=/usr/lib/jvm/java-21-openjdk-amd64/bin/java -Xmx512m -jar /opt/jenkins/jenkins.war --httpPort=8080
```
Also disable unattended-upgrades (surprise reboots kill builds), install session-manager-plugin from `s3.amazonaws.com/session-manager-downloads/plugin/latest/ubuntu_64bit/session-manager-plugin.deb`, add swap (docker builds OOM on 1GB).

**Initial admin password:** `/home/jenkins/.jenkins/secrets/initialAdminPassword`. User completes setup wizard in browser (creates own password + optional personal account).

---

## PHASE 2 — CI pipeline (Jenkins + GitHub + ECR)

1. **Repo prep** (in `shoppilot-ai/` inside the user's GitHub repo — monorepo, app code already exists):
   - Replace/overwrite `Jenkinsfile` (EC2 flavor): stages = Checkout → Backend tests (`uv sync --frozen --all-extras --python 3.12` + pytest) → Frontend typecheck/build (`npm ci --legacy-peer-deps`) → BuildKit build ×4 → `trivy image --severity CRITICAL --ignore-unfixed --exit-code 1` → ECR push (tag `${GIT_COMMIT:0:7}-${BUILD_NUMBER}`) → Deploy stage (Phase 3: ansible) → Verify health.
   - BuildKit on host: plain `docker build` with `DOCKER_BUILDKIT=1` (no socket-sharing problem on a VM).
2. **Jenkins plugins** (script console via crumb+cookie+admin:password → `/scriptText`; install via `updateCenter.getPlugin(id).deploy()` and poll until done, then restart): `workflow-aggregator`, `git`, `github`, `credentials-binding`. Verify with `pluginManager.plugins`.
3. **Credentials:** `github-credentials` (UsernamePassword: git user + PAT) via script console (SystemCredentialsProvider).
4. **Jenkins job** `shoppilot-ci` via script console: CpsScmFlowDefinition(GitSCM(userRemoteConfig url/credentials), scriptPath `shoppilot-ai/Jenkinsfile`), concurrentBuild=false.
5. **GitHub webhook:** PATCH existing hook or create: URL `http://<jenkins-ip>:8080/github-webhook/`, events: push, content_type json. Verify ping → Jenkins log shows `PING webhook received`.
6. **App node deploy config** (via SSM): `/opt/shoppilot/docker-compose.yml` (7 services, image tags `${REGISTRY}/shopilot-dev/<svc>:${IMAGE_TAG}` — SINGLE `$`, double-`$$` renders literal!), `.env` from SSM param, `/usr/local/bin/app-deploy.sh`, `/usr/local/bin/ecr-login.sh` (hourly systemd timer), nginx.conf.
7. **Disk management (critical on t3.micro):** jenkins EBS 25GB; pipeline post-cleanup (`docker builder prune --keep-storage 1g`, rm venv/node_modules between stages); docker daemon log rotation (max-size 20m).
8. **Stability:** jenkins JVM `-Xmx512m`; unattended-upgrades disabled on both nodes.

**Gate:** build ends SUCCESS; images in ECR with scan COMPLETE; `curl http://<app-ip>/api/health` = 200; frontend `/overview` 200; `/widget.js` 200.

**Known fixes applied:** `npm ci --legacy-peer-deps` (peer conflicts); Trivy CRITICAL gate forced 3 real fixes: pyjwt 2.10.1→2.14.0, langchain-core 0.3.28→0.3.81, widget Dockerfile `apk upgrade` (brotli); app container `DATABASE_URL` scheme must be `postgresql+asyncpg://` (async SQLAlchemy).

---

## PHASE 3 — CD via Ansible over SSM

Files in repo: `shoppilot-ai/infrastructure/ansible/{ansible.cfg, inventory/dev.yml, playbooks/deploy.yml, playbooks/rollback.yml, README.md}`.

- **inventory/dev.yml:** host `app`, `ansible_connection: community.aws.aws_ssm`, instance ID, bucket `shoppilot-ansible-<account>` (aws_ssm plugin REQUIRES an S3 bucket for module staging — create it; jenkins role needs s3:Get/Put/Delete/List/GetBucketLocation on it).
- **deploy.yml flow:** read current tag from `/opt/shoppilot/deployment-history.txt` (rollback target) → no-op guard if same tag → `copy` envgen script + run it (NO heredocs in tasks: YAML/SSM mangles them; no `set -o pipefail`: ansible shell = dash; `become: true` since SSM user is ssm-user) → ecr-login → **Alembic migration: `docker compose run --rm --entrypoint "" backend sh -c "cd /srv/app/database && alembic upgrade head"`** (must cd into database dir: `prepend_sys_path` is cwd-relative) → `compose pull` → block: `compose up -d` + health 90s / rescue: rollback previous tag + re-health + fail → append history.
- **Jenkins host needs:** ansible, python3-boto3, amazon.aws+community.aws collections, session-manager-plugin (deb from s3 `session-manager-downloads/plugin/latest/ubuntu_64bit/`).
- **Rollback job** `shoppilot-rollback` (script console): inline pipeline; `git` step with credentialsId github-credentials (NOT `checkout scm` — inline pipelines only); params.IMAGE_TAG Groovy-interpolated into sh (double quotes, not single).

**Gate:** deploy build SUCCESS (migrations ran: look for `Running upgrade` lines); rollback job SUCCESS → previous tag live; redeploy latest → newest tag live. History file grows on app node.

---

## END STATE (what user gets)

| URL | What |
|---|---|
| http://<app-ip> | Next.js admin (`/overview`), FastAPI `/api/health`, widget `/widget.js` |
| http://<jenkins-ip>:8080 | Jenkins; jobs shoppilot-ci + shoppilot-rollback |

Flow: push → webhook → tests → BuildKit → Trivy(CRITICAL gate) → ECR immutable → Ansible-over-SSM deploy (migrations + auto-rollback) → health.

**Cost:** ~$0–8/mo (free tier; jenkins 25GB disk ≈ $0.80 over 30GB shared allowance). **Shutdown:** `~/shoppilot-aws/dev-shutdown.sh` (destroy EC2/ALB-less app+jenkins, stop RDS if exists → ~$3/mo); restart: `dev-restart.sh`. True $0: also `terraform destroy` + delete ECR images.

---

## TROUBLESHOOT INDEX (symptoms seen + fixes)

| Symptom | Fix |
|---|---|
| Terraform: InvalidClientTokenId | export-credentials env; remove `profile` from provider |
| Auto Mode/K8s not applicable here | (legacy EKS path abandoned; do not mix) |
| Jenkins pkg.jenkins.io GPG NO_PUBKEY | WAR + systemd install, Java 21 |
| Jenkins restarts mid-build | -Xmx512m; disable unattended-upgrades; swap |
| `no space left on device` | 25GB jenkins disk; builder prune; rm venv/node_modules |
| npm ERESOLVE | `--legacy-peer-deps` fallback |
| Trivy CRITICAL blocks push | Fix pinned deps (real CVEs) — never disable gate silently |
| aws_ssm NoneType/GetBucketLocation/DeleteObject | create S3 bucket + role s3 perms + session-manager-plugin |
| Playbook "Destination not writable" | `become: true` |
| `Illegal option -o pipefail` | dash-safe: `set -eu` |
| compose `$${VAR}` literal | single `$` in compose files (compose interpolates from `.env`) |
| Alembic "No module named app.core" | run from `/srv/app/database` |
| psycopg2 missing | URL scheme `postgresql+asyncpg://` |
| `checkout scm` in inline pipeline | use `git` step instead |
| `${params.X}` Bad substitution | Groovy-interpolate (double quotes) in inline pipelines |
| aws login session dies in background | setsid + fifo + write code into fifo while process alive; launcher command must exit fast (tool timeout kills process group) |
