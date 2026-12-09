# ShopPilot AI — CI/CD Q&A (asked & answered)

Every question raised while building the EC2 CI/CD pipeline, rephrased for clarity, with the verified answer. Companion to `CICD-BUILD-RUNBOOK.md` and `README.md` in this folder.

---

## 1. How do I authenticate to AWS from my local machine?

**Q:** What are the login commands for this AWS account?

**A:**
```bash
aws login                 # browser flow; short-term credentials, auto-rotate 15min, valid up to 12h
aws login --remote        # headless: opens URL, paste back the auth blob
aws sts get-caller-identity --profile shopilotai   # verify
aws configure set region ap-south-1 --profile shopilotai
```
Requires AWS CLI ≥ 2.32.0. Sessions are short-lived — never put them in code or pipelines.

---

## 2. What does it cost if I stop things after building them?

**Q:** If I create EKS/RDS/EC2 and then stop everything, do I still pay? Recalculate after free-tier constraints.

**A (final, free-tier dev design):**

| Resource | Running | After `dev-shutdown.sh` | After full `terraform destroy` |
|---|---|---|---|
| App EC2 (t3.micro) | $0 (750h free) | $0 (terminated) | $0 |
| Jenkins EC2 (t3.micro) | ~$0–7.6/mo (shared 750h) | $0 | $0 |
| ALB | removed (direct :80) | — | — |
| RDS / ElastiCache / Secrets Manager | **removed** (pgvector + Redis + SSM instead) | — | — |
| EBS (15+25GB gp3) | ~$0.80 (10GB over 30GB free allowance) | $0 | $0 |
| ECR images | ~pennies | ~pennies | $0 (delete images) |
| SSM Parameter Store | free | free | free |

Rules to remember: **ElastiCache cannot be stopped** (delete to stop paying); **RDS stopped still bills storage** and auto-restarts after 7 days; EC2 stopped still bills EBS; **ALB has no stop** — only delete.

---

## 3. How do I completely remove a terminated EC2 from the list?

**A:** You can't — terminated instances stay listed ~24h, then vanish automatically. Filter with `instance-state-name` to hide them sooner. They cost nothing.

---

## 4. Is the system connected / how do I connect to an EKS cluster?

**A (historical — EKS path was later abandoned for EC2):**
```bash
aws eks update-kubeconfig --region ap-south-1 --name shopilotai
kubectl get nodes
```
The EC2 architecture does not use kubectl at all.

---

## 5. How is deployment handled? Which script/tool does CD?

**A:** No separate CD tool. **Jenkins orchestrates; Ansible over AWS SSM executes.**
- CI = `shoppilot-ai/Jenkinsfile` (Jenkins job `shoppilot-ci`): tests → BuildKit → Trivy → ECR push.
- CD = `shoppilot-ai/infrastructure/ansible/playbooks/deploy.yml` (Jenkins job runs `ansible-playbook` — each task executes on the app EC2 through **SSM RunCommand**; no SSH keys anywhere).
- Rollback = `playbooks/rollback.yml`, wrapped in Jenkins job `shoppilot-rollback`.

---

## 6. Show the whole CI & CD flow

**A:**
```
git push → GitHub webhook → Jenkins (shoppilot-ci)
  → checkout → backend tests (uv/py3.12) → frontend builds
  → Docker BuildKit ×4 images → Trivy (CRITICAL gate)
  → push ECR (immutable sha-build# tags)
  → ansible-playbook deploy.yml (over SSM):
      read previous tag → regenerate .env from SSM Parameter Store
      → Alembic migrations on live DB → docker compose pull + up -d
      → health check /api/health
         PASS → tag appended to deployment-history.txt
         FAIL → automatic rollback to previous tag
```

---

## 7. Where exactly does `deploy.yml` live — server or git?

**A:** **Git (GitHub) is the only permanent home** — `shoppilot-ai/infrastructure/ansible/playbooks/deploy.yml`. Jenkins clones the repo fresh every build (workspace copy is ephemeral). The app server never holds the playbook; it only receives the individual commands SSM executes. Edit in git → push → next deploy uses it automatically.

---

## 8. Is Ansible installed? Where?

**A:** Only on the **Jenkins EC2** (control node): `ansible 2.16` + `amazon.aws`/`community.aws` collections + `python3-boto3` + `session-manager-plugin`. The app EC2 runs no Ansible — it just executes the commands Jenkins sends via SSM.

---

## 9. What is SSM and why do we use it here?

**A:** AWS Systems Manager — two features used:
1. **RunCommand/Session** — execute shell on the app EC2 via AWS API through the pre-installed SSM agent. No SSH keys, no open port 22, every command auditable in CloudTrail. Jenkins authenticates via its **EC2 IAM role**.
2. **Parameter Store** (free SecureString) — `/shoppilot/dev/app-config` holds all secrets (DB password, JWT/encryption keys, LLM keys). The deploy regenerates `/opt/shoppilot/.env` from it at deploy time — secrets never live in the repo or inside images.

---

## 10. What is Alembic?

**A:** The **database migration tool for SQLAlchemy** — like git for your Postgres schema. `backend/database/migrations/versions/*.py` each contain `upgrade()`/`downgrade()`; `alembic_version` table tracks what's applied. In the deploy flow, migrations run **against the live DB before the new containers start** (rule: each migration must be backward compatible with the previous release, so old code keeps working during the switch). Gotcha learned: run it from `/srv/app/database` (alembic's `prepend_sys_path` is cwd-relative) with `postgresql+asyncpg://` URL scheme.

---

## 11. Which script/code actually transfers the app to the server?

**A:** It's a **pull model** — nothing is pushed to the server:
1. **Jenkinsfile "Push to ECR"** (on Jenkins): `docker push` the 4 images to `ECR/shopilot-dev/<svc>:<sha-build#>`.
2. **deploy.yml tasks** (on app EC2 via SSM): `envgen.py` writes new `IMAGE_TAG` into `.env` → `docker compose pull` (downloads those images from ECR — auth via `/usr/local/bin/ecr-login.sh` using the instance IAM role) → `docker compose up -d` swaps containers.
The containers ARE the app; no source code is ever copied to the server.

---

## 12. What is the `shoppilot-rollback` Jenkins job for?

**A:** One-click undo of a bad release. Parameter `IMAGE_TAG` empty → rolls back to the **previous** release (from `/opt/shoppilot/deployment-history.txt`); with a tag → rolls back to that specific version. It re-points containers at an image already in ECR — recovery in seconds, no rebuild. Use it when a deploy *succeeded* (health 200) but the app misbehaves; if a deploy *failed* mid-pipeline, the playbook's `rescue` block already auto-rolled back. Every rollback is recorded in history.

---

## 13. What runs on each EC2?

**A (verified live):**
- **EC2‑1 Jenkins (t3.medium):** Jenkins WAR (:8080), Docker+BuildKit, Trivy, Node 22, uv/py3.12, AWS CLI, Ansible, git. Pure CI — no app code.
- **EC2‑2 App (t3.micro):** 7 Docker containers — nginx (public :80 router), FastAPI backend (:8000, LangGraph/RAG/guardrails), Celery worker, Next.js frontend (:3000), chat widget, Postgres+pgvector (:5432 internal), Redis (:6379 internal). Plus Docker, SSM agent, AWS CLI.

---

## 14. Jenkins access — URL and password?

**A:** http://43.204.30.60:8080 — username `admin`. Initial password lived at `/home/jenkins/.jenkins/secrets/initialAdminPassword` (only until the setup wizard is completed — after that it's the password the user set, or an API token created under user → Security → API Token). JENKINS_HOME is `/home/jenkins/.jenkins` (WAR install), **not** `/var/lib/jenkins`.

---

## 15. Why did we abandon EKS for this app? (context for future decisions)

**A:** The EKS/Jenkins/ArgoCD design worked but cost ~$100+/mo fixed (control plane + ALB + RDS + ElastiCache) and the requirement changed to free-tier EC2-only experimentation. The EC2 design moved DB/Redis into containers on the app node, replaced ALB with direct nginx, replaced Secrets Manager with SSM Parameter Store, and replaced ArgoCD/GitOps with Ansible-over-SSM. Production pattern to scale later: ALB + ASG + RDS Multi-AZ + ElastiCache — the Terraform modules for those already exist in `~/shoppilot-aws/terraform/modules/`.

---

## 16. What CVEs did the pipeline catch (proof the security gate works)?

**A:** Three real ones, all fixed and re-gated green:
| CVE | Package | Fix |
|---|---|---|
| CVE-2026-102268 | pyjwt 2.10.1 | → 2.14.0 |
| CVE-2025-68664 | langchain-core 0.3.28 | → 0.3.81 |
| CVE-2026-111497 | brotli (widget image) | `apk upgrade` in Dockerfile |

Gate: `trivy image --severity CRITICAL --ignore-unfixed --exit-code 1` — HIGH findings are reported but don't block in dev.
