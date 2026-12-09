# Ansible deployment (EC2 architecture)

Executed **on the Jenkins instance**, targeting the app instance over
**AWS SSM** (no SSH, no keys — IAM-role based).

## Layout
- `ansible.cfg` — defaults
- `inventory/dev.yml` — app instance (aws_ssm connection); staging/prod add their own
- `playbooks/deploy.yml` — rolling deploy with automatic rollback on health failure
- `playbooks/rollback.yml` — manual rollback to previous (or explicit) tag

## Deploy flow (what deploy.yml does, in order)
1. Read current tag from `/opt/shoppilot/deployment-history.txt` (becomes the rollback target)
2. Regenerate `/opt/shoppilot/.env` from SSM Parameter Store (secrets never live in the repo)
3. ECR login via instance IAM role
4. **Alembic migrations run against the live DB before the switch**
   (rule: migrations must be backward-compatible for one release)
5. `docker compose pull` new immutable tag
6. `docker compose up -d` — only changed containers restart
7. Health check `/api/health` (90s window)
8. Success → append tag to history; Failure → **automatic rollback** to previous tag + re-health-check

## Run locally (from the Jenkins instance)
```bash
cd /home/jenkins/shoppilot-aws   # repo checkout on the controller
cd shoppilot-ai/infrastructure/ansible
ansible-playbook playbooks/deploy.yml -e image_tag=<sha-build#>
ansible-playbook playbooks/rollback.yml                # auto previous
ansible-playbook playbooks/rollback.yml -e image_tag=<tag>
```

Jenkins runs the same playbooks — see the `Deploy to app (Ansible)` stage in `shoppilot-ai/Jenkinsfile`.
