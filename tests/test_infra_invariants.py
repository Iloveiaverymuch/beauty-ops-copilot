"""Offline static invariant tests for W6 (SPEC-015): GCP Cloud Run + Cloud SQL + Secret Manager Terraform."""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ADVISOR_TF = ROOT / "infra" / "advisor.tf"


def test_advisor_tf_enforces_sse_and_otel_invariants():
    tf = ADVISOR_TF.read_text(encoding="utf-8")
    assert "cpu_idle = false" in tf  # --no-cpu-throttling for SSE & OTel flush
    assert 'name  = "OTEL_TRACES_SAMPLER"' in tf
    assert 'value = "always_on"' in tf
    assert 'name  = "OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT"' in tf
    assert 'value = "NO_CONTENT"' in tf
    assert "min_instance_count = 1" in tf


def test_advisor_tf_wires_cloud_sql_sessions_and_secret_manager():
    tf = ADVISOR_TF.read_text(encoding="utf-8")
    assert 'database_version    = "POSTGRES_16"' in tf
    assert 'name     = "adk_sessions"' in tf
    assert 'name  = "SESSIONS"' in tf and 'value = "database"' in tf
    assert "google_secret_manager_secret" in tf
    assert "secret_key_ref" in tf
    assert "advisor_auth_secret" in tf and "advisor_database_url" in tf


def test_advisor_tf_uses_least_privilege_service_account():
    tf = ADVISOR_TF.read_text(encoding="utf-8")
    assert "google_service_account" in tf
    assert "roles/aiplatform.user" in tf
    assert "roles/cloudsql.client" in tf
    assert "roles/secretmanager.secretAccessor" in tf
    # Never grant overly broad primitive roles
    assert "roles/owner" not in tf
    assert "roles/editor" not in tf


def test_advisor_tf_has_balanced_braces_and_docs_exist():
    tf = ADVISOR_TF.read_text(encoding="utf-8")
    assert tf.count("{") == tf.count("}")
    assert (ROOT / "docs" / "DEPLOY_RUNBOOK.md").exists()
    assert (ROOT / "docs" / "ADR-006-cloud-run-vs-agent-engine.md").exists()
