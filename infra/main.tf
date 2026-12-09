terraform {
  required_version = ">= 1.6"
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 6.0"
    }
  }
}

provider "google" {
  project = var.project_id
  region  = var.region
}

# Enable only the APIs Phase 0-1 need.
resource "google_project_service" "apis" {
  for_each = toset([
    "run.googleapis.com",
    "pubsub.googleapis.com",
    "cloudscheduler.googleapis.com",
    "secretmanager.googleapis.com",
    "artifactregistry.googleapis.com",
    "storage.googleapis.com",
  ])
  service            = each.value
  disable_on_destroy = false
}

# Least-privilege service account for the Savesmi agent runtime.
resource "google_service_account" "runtime" {
  account_id   = "savesmi-agent-runtime"
  display_name = "Savesmi Agent Runtime (Cloud Run)"
}

# Raw scrape captures + nightly Neon pg_dump backups (auto-pruned after 30 days to stay cheap).
resource "google_storage_bucket" "data" {
  name                        = "${var.project_id}-savesmi-data"
  location                    = var.region
  uniform_bucket_level_access = true

  lifecycle_rule {
    condition {
      age = 30
    }
    action {
      type = "Delete"
    }
  }
}

resource "google_storage_bucket_iam_member" "runtime_bucket" {
  bucket = google_storage_bucket.data.name
  role   = "roles/storage.objectAdmin"
  member = "serviceAccount:${google_service_account.runtime.email}"
}

# Event bus: Pub/Sub topic + dead-letter topic.
resource "google_pubsub_topic" "events" {
  name = "savesmi-events"
  depends_on = [google_project_service.apis]
}

resource "google_pubsub_topic" "dlq" {
  name = "savesmi-events-dlq"
  depends_on = [google_project_service.apis]
}

resource "google_pubsub_topic_iam_member" "runtime_publish" {
  topic  = google_pubsub_topic.events.name
  role   = "roles/pubsub.publisher"
  member = "serviceAccount:${google_service_account.runtime.email}"
}

# Secret placeholders (populate values with `gcloud secrets versions add`).
resource "google_secret_manager_secret" "secrets" {
  for_each  = toset(["neon-database-url", "gemini-api-key", "telegram-bot-token"])
  secret_id = "savesmi-${each.value}"
  replication {
    auto {}
  }
  depends_on = [google_project_service.apis]
}

resource "google_secret_manager_secret_iam_member" "runtime_secrets" {
  for_each  = google_secret_manager_secret.secrets
  secret_id = each.value.secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.runtime.email}"
}

# Cloud Run service (scale-to-zero, hard max_instance_count = 2 for cost control).
resource "google_cloud_run_v2_service" "api" {
  name     = "savesmi-api"
  location = var.region
  ingress  = "INGRESS_TRAFFIC_ALL"

  template {
    service_account = google_service_account.runtime.email
    scaling {
      min_instance_count = 0
      max_instance_count = 2
    }
    containers {
      image = var.container_image
      resources {
        limits = {
          cpu    = "1"
          memory = "512Mi"
        }
        cpu_idle = true
      }
      env {
        name  = "SAVESMI_ENV"
        value = "prod"
      }
      env {
        name  = "BUS_BACKEND"
        value = "pubsub"
      }
      env {
        name  = "GCP_PROJECT"
        value = var.project_id
      }
      env {
        name  = "OWNER_EMAIL"
        value = var.owner_email
      }
      env {
        name = "DATABASE_URL"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.secrets["neon-database-url"].secret_id
            version = "latest"
          }
        }
      }
      env {
        name = "GEMINI_API_KEY"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.secrets["gemini-api-key"].secret_id
            version = "latest"
          }
        }
      }
    }
  }

  depends_on = [google_project_service.apis]
}

# Pub/Sub push subscription -> Cloud Run /api/internal/pubsub
resource "google_pubsub_subscription" "events_push" {
  name  = "savesmi-events-push"
  topic = google_pubsub_topic.events.name

  push_config {
    push_endpoint = "${google_cloud_run_v2_service.api.uri}/api/internal/pubsub"
    oidc_token {
      service_account_email = google_service_account.runtime.email
    }
  }

  dead_letter_policy {
    dead_letter_topic     = google_pubsub_topic.dlq.id
    max_delivery_attempts = 5
  }
}
