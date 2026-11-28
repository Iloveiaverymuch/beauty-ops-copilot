# GCP Cloud Run Deployment Runbook (`advisor-api`)

> **Safety Gate:** Every command below that creates or mutates GCP resources requires explicit human approval. Local CI (`uv run scripts/verify.py`) never touches GCP.

## 1. Prerequisites
- GCP project with billing enabled and required APIs:
  ```bash
  gcloud services enable \
    run.googleapis.com \
    sqladmin.googleapis.com \
    secretmanager.googleapis.com \
    aiplatform.googleapis.com \
    cloudtrace.googleapis.com \
    logging.googleapis.com \
    bigquery.googleapis.com \
    artifactregistry.googleapis.com
  ```
- Terraform `>= 1.6` and `gcloud` authenticated (`gcloud auth application-default login`).

## 2. Populate Secrets Out-of-Band (Never in Git or `.tfvars`)
```bash
# 1. Mint a strong 32-byte signing key for AUTH_SECRET
openssl rand -hex 32 | gcloud secrets versions add advisor-auth-secret --data-file=-

# 2. Store Cloud SQL asyncpg URL (using the Cloud SQL Unix socket mount /cloudsql/<CONN_NAME>)
printf 'postgresql+asyncpg://adk:<STRONG_PASSWORD>@/adk_sessions?host=/cloudsql/<PROJECT>:<REGION>:beauty-ops-adk-sessions' \
  | gcloud secrets versions add advisor-database-url --data-file=-
```

## 3. Plan-Only Terraform Workflow
```bash
cd infra
terraform init
terraform validate
terraform plan -var="project_id=<YOUR_GCP_PROJECT>" -out=tfplan
```
Inspect `tfplan` carefully and verify:
- `google_cloud_run_v2_service.advisor_api` has `cpu_idle = false` (`--no-cpu-throttling`).
- `OTEL_TRACES_SAMPLER = "always_on"` and `OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT = "NO_CONTENT"`.
- `advisor-api-sa` has least-privilege roles only (no `owner`/`editor`).
- Only run `terraform apply tfplan` after explicit sign-off.

## 4. Build & Push Container Image
```bash
gcloud builds submit \
  --tag europe-west1-docker.pkg.dev/<YOUR_GCP_PROJECT>/agents/advisor-api:$(git rev-parse --short HEAD) \
  -f deploy/Dockerfile.copilot .
```

## 5. Post-Deploy Smoke Checks
```bash
# 1. Health check (via Cloud Run proxy for private service)
gcloud run services proxy advisor-api --region=europe-west1 --port=8000
curl -s http://127.0.0.1:8000/health

# 2. Verify 401 on unauthenticated /chat/sync
curl -i -s -X POST http://127.0.0.1:8000/chat/sync -H "Content-Type: application/json" -d '{"message":"bonjour"}' | head -n 1

# 3. Verify Cloud Trace spans appear with NO_CONTENT
# Open Cloud Trace Explorer -> filter service.name="advisor-api"
```

## 6. Instant Rollback
Route 100% traffic back to the previous healthy Cloud Run revision:
```bash
gcloud run services update-traffic advisor-api \
  --region=europe-west1 \
  --to-revisions=<PREVIOUS_REVISION>=100
```
