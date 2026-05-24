"""Tests for retention exception governance metadata."""

from datetime import datetime, timedelta, timezone

import pytest

from src.common.retention_exceptions import (
    RetentionException,
    RetentionExceptionError,
    RetentionExceptionRegistry,
)

# Fixed reference time for deterministic tests
NOW = datetime(2030, 5, 22, 12, 0, 0, tzinfo=timezone.utc)


class TestRetentionExceptionFields:
    """Acceptance criterion: exceptions require owner, reason, expiration, and review date."""

    def test_add_exception_with_all_required_fields(self):
        registry = RetentionExceptionRegistry()
        exc = registry.add(
            artifact_category="vectors",
            owner="privacy-team",
            reason="legal hold review",
            expires_at=NOW + timedelta(days=30),
            review_at=NOW + timedelta(days=7),
        )
        assert exc.owner == "privacy-team"
        assert exc.reason == "legal hold review"
        assert exc.artifact_category == "vectors"

    def test_add_exception_missing_owner_raises(self):
        registry = RetentionExceptionRegistry()
        with pytest.raises(RetentionExceptionError, match="owner"):
            registry.add(
                artifact_category="vectors",
                owner="",
                reason="audit hold",
                expires_at=NOW + timedelta(days=14),
                review_at=NOW + timedelta(days=3),
            )

    def test_add_exception_none_owner_raises(self):
        registry = RetentionExceptionRegistry()
        with pytest.raises(RetentionExceptionError, match="owner"):
            registry.add(
                artifact_category="vectors",
                owner=None,
                reason="audit hold",
                expires_at=NOW + timedelta(days=14),
                review_at=NOW + timedelta(days=3),
            )

    def test_add_exception_missing_reason_raises(self):
        registry = RetentionExceptionRegistry()
        with pytest.raises(RetentionExceptionError, match="reason"):
            registry.add(
                artifact_category="vectors",
                owner="privacy-team",
                reason="",
                expires_at=NOW + timedelta(days=14),
                review_at=NOW + timedelta(days=3),
            )

    def test_add_exception_none_reason_raises(self):
        registry = RetentionExceptionRegistry()
        with pytest.raises(RetentionExceptionError, match="reason"):
            registry.add(
                artifact_category="vectors",
                owner="privacy-team",
                reason=None,
                expires_at=NOW + timedelta(days=14),
                review_at=NOW + timedelta(days=3),
            )

    def test_add_exception_naive_expires_at_raises(self):
        registry = RetentionExceptionRegistry()
        with pytest.raises(RetentionExceptionError, match="timezone"):
            registry.add(
                artifact_category="vectors",
                owner="privacy-team",
                reason="hold",
                expires_at=datetime(2030, 6, 1),
                review_at=NOW + timedelta(days=3),
            )

    def test_add_exception_naive_review_at_raises(self):
        registry = RetentionExceptionRegistry()
        with pytest.raises(RetentionExceptionError, match="timezone"):
            registry.add(
                artifact_category="vectors",
                owner="privacy-team",
                reason="hold",
                expires_at=NOW + timedelta(days=14),
                review_at=datetime(2030, 5, 25),
            )

    def test_add_exception_blank_category_raises(self):
        registry = RetentionExceptionRegistry()
        with pytest.raises(RetentionExceptionError, match="artifact_category"):
            registry.add(
                artifact_category="  ",
                owner="privacy-team",
                reason="hold",
                expires_at=NOW + timedelta(days=14),
                review_at=NOW + timedelta(days=3),
            )


class TestGovernanceValidation:
    """Acceptance criterion: expired exceptions fail governance validation."""

    def test_validate_active_exception_succeeds(self):
        registry = RetentionExceptionRegistry()
        registry.add(
            artifact_category="vectors",
            owner="privacy-team",
            reason="legal hold",
            expires_at=NOW + timedelta(days=30),
            review_at=NOW + timedelta(days=7),
        )
        result = registry.validate_governance(now=NOW)
        assert len(result) == 1

    def test_validate_expired_exception_raises(self):
        registry = RetentionExceptionRegistry()
        # Create an exception that expires before NOW
        exc = RetentionException(
            artifact_category="raw-payloads",
            owner="data-owner",
            reason="incident response preservation",
            expires_at=NOW - timedelta(minutes=1),
            review_at=NOW - timedelta(days=2),
            exception_id="expired-test",
            created_at=NOW - timedelta(days=5),
        )
        # Manually inject — .validate() at add time would reject expired ones
        registry._exceptions["expired-test"] = exc

        with pytest.raises(RetentionExceptionError, match="expired-test.*expired"):
            registry.validate_governance(now=NOW)

    def test_review_date_after_expiration_fails(self):
        registry = RetentionExceptionRegistry()
        # Review date is AFTER the expiration date — invalid governance
        exc = RetentionException(
            artifact_category="embeddings",
            owner="ml-governance",
            reason="model rollback audit",
            expires_at=NOW + timedelta(days=5),
            review_at=NOW + timedelta(days=10),
            exception_id="bad-review",
            created_at=NOW,
        )
        registry._exceptions["bad-review"] = exc

        with pytest.raises(RetentionExceptionError, match="review date must not be after expiration"):
            registry.validate_governance(now=NOW)

    def test_add_already_expired_exception_rejected(self):
        registry = RetentionExceptionRegistry()
        with pytest.raises(RetentionExceptionError, match="expired"):
            registry.add(
                artifact_category="raw-payloads",
                owner="data-owner",
                reason="incident response",
                expires_at=NOW - timedelta(hours=1),
                review_at=NOW - timedelta(days=2),
                now=NOW,
            )

    def test_add_review_after_expiration_rejected(self):
        registry = RetentionExceptionRegistry()
        with pytest.raises(RetentionExceptionError, match="review date must not be after expiration"):
            registry.add(
                artifact_category="vectors",
                owner="ml-team",
                reason="model audit",
                expires_at=NOW + timedelta(days=3),
                review_at=NOW + timedelta(days=5),
            )


class TestActiveReportByOwner:
    """Acceptance criterion: reports group active exceptions by owner."""

    def test_report_groups_by_owner(self):
        registry = RetentionExceptionRegistry()
        registry.add(
            artifact_category="embeddings",
            owner="ml-governance",
            reason="rollback audit",
            expires_at=NOW + timedelta(days=5),
            review_at=NOW + timedelta(days=1),
            exception_id="ml-2",
        )
        registry.add(
            artifact_category="search-index",
            owner="search-team",
            reason="regulatory export hold",
            expires_at=NOW + timedelta(days=10),
            review_at=NOW + timedelta(days=2),
            exception_id="search-1",
        )
        registry.add(
            artifact_category="model-cache",
            owner="ml-governance",
            reason="customer deletion reconciliation",
            expires_at=NOW + timedelta(days=2),
            review_at=NOW + timedelta(days=1),
            exception_id="ml-1",
        )

        report = registry.active_report_by_owner(now=NOW)

        # Owners are sorted alphabetically
        assert list(report.keys()) == ["ml-governance", "search-team"]
        # ml-governance exceptions sorted by expires_at then exception_id
        ml_entries = report["ml-governance"]
        assert len(ml_entries) == 2
        assert ml_entries[0]["exception_id"] == "ml-1"
        assert ml_entries[0]["artifact_category"] == "model-cache"
        assert ml_entries[1]["exception_id"] == "ml-2"
        # search-team
        search_entries = report["search-team"]
        assert len(search_entries) == 1
        assert search_entries[0]["reason"] == "regulatory export hold"

    def test_report_includes_all_required_fields(self):
        registry = RetentionExceptionRegistry()
        registry.add(
            artifact_category="vectors",
            owner="privacy-team",
            reason="legal hold",
            expires_at=NOW + timedelta(days=7),
            review_at=NOW + timedelta(days=3),
            exception_id="pv-1",
        )

        report = registry.active_report_by_owner(now=NOW)
        entry = report["privacy-team"][0]
        assert "exception_id" in entry
        assert "artifact_category" in entry
        assert "reason" in entry
        assert "expires_at" in entry
        assert "review_at" in entry

    def test_report_empty_registry(self):
        registry = RetentionExceptionRegistry()
        report = registry.active_report_by_owner(now=NOW)
        assert report == {}


class TestRetentionExceptionDirectConstruction:
    """Additional coverage for RetentionException dataclass."""

    def test_create_with_valid_fields(self):
        exc = RetentionException(
            artifact_category="vectors",
            owner="privacy-team",
            reason="compliance hold",
            expires_at=NOW + timedelta(days=14),
            review_at=NOW + timedelta(days=5),
        )
        assert exc.owner == "privacy-team"
        assert exc.reason == "compliance hold"
        assert exc.exception_id is not None

    def test_create_with_custom_id(self):
        exc = RetentionException(
            artifact_category="vectors",
            owner="team-a",
            reason="audit",
            expires_at=NOW + timedelta(days=14),
            review_at=NOW + timedelta(days=3),
            exception_id="custom-id-123",
        )
        assert exc.exception_id == "custom-id-123"
