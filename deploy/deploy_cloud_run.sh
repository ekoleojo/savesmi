#!/usr/bin/env bash
# Deploy Savesmi backend + web to Cloud Run (savesmi-prod, europe-west1) via local Docker + Artifact Registry.
set -euo pipefail

PROJECT_ID="${GCP_PROJECT:-savesmi-prod}"
REGION="${GCP_REGION:-europe-west1}"
REPO="savesmi"
SA="savesmi-agent-runtime@${PROJECT_ID}.iam.gserviceaccount.com"
REGISTRY="${REGION}-docker.pkg.dev"

echo "==> Targeting project=${PROJECT_ID} region=${REGION}"
gcloud config set project "${PROJECT_ID}" --quiet
gcloud auth configure-docker "${REGISTRY}" --quiet

API_IMAGE="${REGISTRY}/${PROJECT_ID}/${REPO}/savesmi-api:latest"
echo "==> Building & pushing ${API_IMAGE}"
docker build -q -t "${API_IMAGE}" backend
docker push -q "${API_IMAGE}"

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

WEB_IMAGE="${REGISTRY}/${PROJECT_ID}/${REPO}/savesmi-web:latest"
echo "==> Building & pushing ${WEB_IMAGE} (pointing at ${API_URL})"
docker build -q --build-arg "SAVESMI_API_URL=${API_URL}" -t "${WEB_IMAGE}" web
docker push -q "${WEB_IMAGE}"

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
