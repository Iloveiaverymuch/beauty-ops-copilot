# W6 (SPEC-015): Advisor Cloud Run v2 + Cloud SQL (Sessions) + Secret Manager + Least-Privilege SA
# PLAN-ONLY by default: never run `terraform apply` without explicit human authorization.

resource "google_service_account" "advisor_sa" {
  account_id   = "advisor-api-sa"
  display_name = "Beauty Advisor API Runtime (Least Privilege)"
  project      = var.project_id
}

locals {
  advisor_sa_roles = toset([
    "roles/aiplatform.user",
    "roles/cloudsql.client",
    "roles/secretmanager.secretAccessor",
    "roles/cloudtrace.agent",
    "roles/logging.logWriter",
    "roles/bigquery.jobUser",
  ])
}

resource "google_project_iam_member" "advisor_sa_bindings" {
  for_each = local.advisor_sa_roles
  project  = var.project_id
  role     = each.value
  member   = "serviceAccount:${google_service_account.advisor_sa.email}"
}

# --- Cloud SQL PostgreSQL 16 for ADK DatabaseSessionService ---

resource "google_sql_database_instance" "adk_sessions" {
  name                = "beauty-ops-adk-sessions"
  project             = var.project_id
  region              = var.region
  database_version    = "POSTGRES_16"
  deletion_protection = var.deletion_protection

  settings {
    tier              = "db-f1-micro"
    availability_type = "ZONAL"

    backup_configuration {
      enabled                        = true
      point_in_time_recovery_enabled = true
    }

    ip_configuration {
      ipv4_enabled = true
    }
  }
}

resource "google_sql_database" "adk_sessions_db" {
  name     = "adk_sessions"
  project  = var.project_id
  instance = google_sql_database_instance.adk_sessions.name
}

# --- Secret Manager (values populated out-of-band via `gcloud secrets versions add`) ---

resource "google_secret_manager_secret" "advisor_auth_secret" {
  secret_id = "advisor-auth-secret"
  project   = var.project_id
  replication {
    auto {}
  }
}

resource "google_secret_manager_secret" "advisor_database_url" {
  secret_id = "advisor-database-url"
  project   = var.project_id
  replication {
    auto {}
  }
}

# --- Cloud Run v2 Service: advisor-api ---

resource "google_cloud_run_v2_service" "advisor_api" {
  name                = "advisor-api"
  project             = var.project_id
  location            = var.region
  ingress             = "INGRESS_TRAFFIC_INTERNAL_LOAD_BALANCER"
  deletion_protection = var.deletion_protection

  template {
    service_account = google_service_account.advisor_sa.email
    timeout         = "300s"

    scaling {
      min_instance_count = 1
      max_instance_count = 10
    }

    volumes {
      name = "cloudsql"
      cloud_sql_instance {
        instances = [google_sql_database_instance.adk_sessions.connection_name]
      }
    }

    containers {
      image = "${var.region}-docker.pkg.dev/${var.project_id}/${var.repo}/advisor-api:${var.initial_image_tag}"

      resources {
        # Equivalent to --no-cpu-throttling: required for SSE streaming & OTel BatchSpanProcessor flush
        cpu_idle = false
        limits = {
          cpu    = "2"
          memory = "1Gi"
        }
      }

      volume_mounts {
        name       = "cloudsql"
        mount_path = "/cloudsql"
      }

      env {
        name  = "GOOGLE_CLOUD_PROJECT"
        value = var.project_id
      }
      env {
        name  = "GOOGLE_CLOUD_LOCATION"
        value = var.vertex_location
      }
      env {
        name  = "GOOGLE_GENAI_USE_VERTEXAI"
        value = "TRUE"
      }
      env {
        name  = "SESSIONS"
        value = "database"
      }
      env {
        name  = "TELEMETRY"
        value = "gcp"
      }
      env {
        # Overrides Cloud Run's unsampled traceparent header (D2.4 finding)
        name  = "OTEL_TRACES_SAMPLER"
        value = "always_on"
      }
      env {
        # GDPR privacy: never export customer prompt/response bodies to Cloud Trace
        name  = "OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT"
        value = "NO_CONTENT"
      }
      env {
        name = "AUTH_SECRET"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.advisor_auth_secret.secret_id
            version = "latest"
          }
        }
      }
      env {
        name = "DATABASE_URL"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.advisor_database_url.secret_id
            version = "latest"
          }
        }
      }
    }
  }
}
