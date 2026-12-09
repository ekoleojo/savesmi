#!/usr/bin/env bash
# Deploy Savesmi backend + web to Cloud Run (savesmi-prod, europe-west1) and register @savesmibot webhook.
set -euo pipefail

PROJECT_ID="${GCP_PROJECT:-savesmi-prod}"
REGION="${GCP_REGION:-europe-west1}"
REPO="savesmi"
SA="savesmi-agent-runtime@${PROJECT_ID}.iam.gserviceaccount.com"

echo "==> Targeting project=${PROJECT_ID} region=${REGION}"
gcloud config set project "${PROJECT_ID}" --quiet

echo "==> Enabling required APIs"
gcloud services enable \
  run.googleapis.com \
  artifactregistry.googleapis.com \
  cloudbuild.googleapis.com \
  secretmanager.googleapis.com \
  cloudscheduler.googleapis.com \
  --quiet

echo "==> Ensuring Artifact Registry repo '${REPO}'"
gcloud artifacts repositories describe "${REPO}" --location="${REGION}" >/dev/null 2>&1 || \
  gcloud artifacts repositories create "${REPO}" --repository-format=docker --location="${REGION}" --quiet

ensure_secret() {
  local name="$1"
  local val="$2"
  gcloud secrets describe "${name}" >/dev/null 2>&1 || \
    gcloud secrets create "${name}" --replication-policy="automatic" --quiet
  printf '%s' "${val}" | gcloud secrets versions add "${name}" --data-file=- --quiet >/dev/null
  gcloud secrets add-iam-policy-binding "${name}" \
    --member="serviceAccount:${SA}" \
    --role="roles/secretmanager.secretAccessor" --quiet >/dev/null
}

echo "==> Syncing secrets to Secret Manager"
ensure_secret "savesmi-neon-database-url" "${DATABASE_URL}"
ensure_secret "savesmi-gemini-api-key" "${SAVESMI_GEMINI_RAW_KEY}"
ensure_secret "savesmi-telegram-bot-token" "${TELEGRAM_BOT_TOKEN}"

API_IMAGE="${REGION}-docker.pkg.dev/${PROJECT_ID}/${REPO}/savesmi-api:latest"
echo "==> Building savesmi-api container"
gcloud builds submit backend --tag "${API_IMAGE}" --quiet

echo "==> Deploying savesmi-api to Cloud Run (scale-to-zero, max 2 instances)"
gcloud run deploy savesmi-api \
  --image "${API_IMAGE}" \
  --region "${REGION}" \
  --service-account "${SA}" \
  --min-instances 0 \
  --max-instances 2 \
  --memory 512Mi \
  --cpu 1 \
  --allow-unauthenticated \
  --set-env-vars "SAVESMI_ENV=prod,BUS_BACKEND=local,GCP_PROJECT=${PROJECT_ID},OWNER_EMAIL=e.koleojo@gmail.com" \
  --set-secrets "DATABASE_URL=savesmi-neon-database-url:latest,SAVESMI_GEMINI_RAW_KEY=savesmi-gemini-api-key:latest,TELEGRAM_BOT_TOKEN=savesmi-telegram-bot-token:latest" \
  --quiet

API_URL=$(gcloud run services describe savesmi-api --region "${REGION}" --format='value(status.url)')
echo "==> savesmi-api live at: ${API_URL}"

echo "==> Registering @savesmibot Telegram webhook"
curl -sS -X POST "https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/setWebhook" \
  -d "url=${API_URL}/api/webhooks/telegram"
echo ""

WEB_IMAGE="${REGION}-docker.pkg.dev/${PROJECT_ID}/${REPO}/savesmi-web:latest"
echo "==> Building savesmi-web container pointed at ${API_URL}"
gcloud builds submit web \
  --config <(cat <<EOF
steps:
- name: 'gcr.io/cloud-builders/docker'
  args: ['build', '--build-arg', 'SAVESMI_API_URL=${API_URL}', '-t', '${WEB_IMAGE}', '.']
images: ['${WEB_IMAGE}']
EOF
) --quiet

echo "==> Deploying savesmi-web to Cloud Run (scale-to-zero, max 2 instances)"
gcloud run deploy savesmi-web \
  --image "${WEB_IMAGE}" \
  --region "${REGION}" \
  --min-instances 0 \
  --max-instances 2 \
  --memory 512Mi \
  --cpu 1 \
  --allow-unauthenticated \
  --set-env-vars "SAVESMI_API_URL=${API_URL}" \
  --quiet

WEB_URL=$(gcloud run services describe savesmi-web --region "${REGION}" --format='value(status.url)')
echo "==> savesmi-web live at: ${WEB_URL}"
echo "==> Done! Map custom domain savesmi.com in Cloud Run -> Manage Custom Domains."
