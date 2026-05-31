#!/bin/bash
# Captain Cool — one-shot deploy to Cloud Run
# Usage: ./deploy.sh <PROJECT_ID> <GEMINI_API_KEY>

set -e

PROJECT_ID="${1:-}"
GEMINI_KEY="${2:-${GEMINI_API_KEY:-}}"
REGION="asia-south1"   # Mumbai — closest to Hyderabad
SERVICE="captain-cool"

if [ -z "$PROJECT_ID" ] || [ -z "$GEMINI_KEY" ]; then
  echo "Usage: ./deploy.sh <PROJECT_ID> <GEMINI_API_KEY>"
  echo "Or:    export GEMINI_API_KEY=... && ./deploy.sh <PROJECT_ID>"
  exit 1
fi

echo "▸ Setting project to $PROJECT_ID"
gcloud config set project "$PROJECT_ID"

echo "▸ Enabling Cloud Run + Cloud Build APIs (one-time)"
gcloud services enable run.googleapis.com cloudbuild.googleapis.com

echo "▸ Deploying $SERVICE to $REGION (this takes 3-5 min the first time)"
gcloud run deploy "$SERVICE" \
  --source . \
  --region "$REGION" \
  --platform managed \
  --allow-unauthenticated \
  --port 8080 \
  --memory 512Mi \
  --cpu 1 \
  --max-instances 3 \
  --set-env-vars "GEMINI_API_KEY=$GEMINI_KEY,GEMINI_MODEL=gemini-flash-latest"

echo ""
echo "✅ Deployed. Live URL:"
gcloud run services describe "$SERVICE" --region "$REGION" --format='value(status.url)'
