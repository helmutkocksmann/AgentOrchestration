"""Tests for dependency review exception manifest validation.

Covers:
  - Valid manifest passes validation
  - Unmatched override detection (dependency not in manifest)
  - Expired exceptions cause validation failure
  - Malformed entries (missing fields) are rejected
  - Duplicate entry IDs are rejected
  - Repository manifest sanity checks
"""

import json
import tempfile
from datetime import datetime, timezone, timedelta
from pathlib import Path

import pytest

# Import from the scripts directory
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from validate_dependency_exceptions import (
    load_manifest,
    validate_exceptions,
    generate_summary,
)


def _write_manifest(data: dict, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2))
    return path


def _valid_entry(overrides: dict | None = None) -> dict:
    """Return a valid exception entry, optionally overriding fields."""
    entry = {
        "id": "ex-test",
        "dependency": {
            "name": "test-pkg",
            "version": "1.0.0",
            "ecosystem": "pypi",
        },
        "owner": "test-owner",
        "reason": "Test reason",
        "expiration": (datetime.now(timezone.utc) + timedelta(days=30)).isoformat(),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "review_decision": "allow_with_exception",
        "severity": "low",
        "cve": None,
    }
    if overrides:
        entry.update(overrides)
    return entry


def _valid_manifest(entries: list[dict] | None = None) -> dict:
    return {
        "version": "1.0.0",
        "description": "Test manifest",
        "exceptions": entries or [_valid_entry()],
    }


class TestLoadManifest:
    def test_load_valid_manifest(self, tmp_path):
        path = tmp_path / ".github" / "dependency-review-exceptions.json"
        _write_manifest(_valid_manifest(), path)
        data = load_manifest(path)
        assert "exceptions" in data

    def test_load_missing_manifest(self, tmp_path):
        path = tmp_path / ".github" / "nonexistent.json"
        with pytest.raises(SystemExit):
            load_manifest(path)


class TestValidManifest:
    def test_valid_entry_passes(self):
        errors = validate_exceptions(_valid_manifest())
        assert errors == []

    def test_multiple_valid_entries_pass(self):
        entries = [
            _valid_entry({"id": "ex-001"}),
            _valid_entry({"id": "ex-002", "dependency": {"name": "other-pkg", "version": "2.0.0", "ecosystem": "pypi"}}),
        ]
        errors = validate_exceptions(_valid_manifest(entries))
        assert errors == []


class TestUnmatchedOverride:
    """Detect overrides that don't match a manifest entry."""

    def test_missing_dependency_name(self):
        manifest = _valid_manifest([_valid_entry({"dependency": {"name": "", "version": "1.0.0", "ecosystem": "pypi"}})])
        errors = validate_exceptions(manifest)
        assert any("dependency missing 'name'" in e for e in errors)

    def test_missing_dependency_version(self):
        manifest = _valid_manifest([_valid_entry({"dependency": {"name": "pkg", "version": "", "ecosystem": "pypi"}})])
        errors = validate_exceptions(manifest)
        assert any("dependency missing 'version'" in e for e in errors)

    def test_missing_dependency_ecosystem(self):
        manifest = _valid_manifest([_valid_entry({"dependency": {"name": "pkg", "version": "1.0.0", "ecosystem": ""}})])
        errors = validate_exceptions(manifest)
        assert any("dependency missing 'ecosystem'" in e for e in errors)


class TestExpiredExceptions:
    def test_expired_entry_fails(self):
        past = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
        manifest = _valid_manifest([_valid_entry({"expiration": past})])
        errors = validate_exceptions(manifest)
        assert any("expired" in e.lower() for e in errors)

    def test_future_entry_passes(self):
        future = (datetime.now(timezone.utc) + timedelta(days=90)).isoformat()
        manifest = _valid_manifest([_valid_entry({"expiration": future})])
        errors = validate_exceptions(manifest)
        assert errors == []


class TestMalformedEntries:
    def test_missing_id(self):
        entry = _valid_entry()
        del entry["id"]
        manifest = _valid_manifest([entry])
        errors = validate_exceptions(manifest)
        assert any("missing required field 'id'" in e for e in errors)

    def test_missing_owner(self):
        entry = _valid_entry()
        del entry["owner"]
        manifest = _valid_manifest([entry])
        errors = validate_exceptions(manifest)
        assert any("missing required field 'owner'" in e for e in errors)

    def test_missing_reason(self):
        entry = _valid_entry()
        del entry["reason"]
        manifest = _valid_manifest([entry])
        errors = validate_exceptions(manifest)
        assert any("missing required field 'reason'" in e for e in errors)

    def test_wrong_review_decision(self):
        manifest = _valid_manifest([_valid_entry({"review_decision": "deny"})])
        errors = validate_exceptions(manifest)
        assert any("review_decision must be" in e for e in errors)

    def test_dependency_not_dict(self):
        manifest = _valid_manifest([_valid_entry({"dependency": "not-a-dict"})])
        errors = validate_exceptions(manifest)
        assert any("'dependency' must be an object" in e for e in errors)

    def test_invalid_expiration_format(self):
        manifest = _valid_manifest([_valid_entry({"expiration": "not-a-date"})])
        errors = validate_exceptions(manifest)
        assert any("invalid expiration format" in e for e in errors)


class TestDuplicateEntries:
    def test_duplicate_ids(self):
        entries = [
            _valid_entry({"id": "ex-dup"}),
            _valid_entry({"id": "ex-dup"}),
        ]
        manifest = _valid_manifest(entries)
        errors = validate_exceptions(manifest)
        assert any("duplicate id" in e for e in errors)


class TestSummaryGeneration:
    def test_summary_with_entries(self):
        manifest = _valid_manifest([_valid_entry()])
        summary = generate_summary(manifest)
        assert "ex-test" in summary
        assert "test-pkg" in summary
        assert "test-owner" in summary

    def test_summary_empty(self):
        manifest = {"version": "1.0.0", "description": "Test", "exceptions": []}
        summary = generate_summary(manifest)
        assert "No active exceptions" in summary

    def test_summary_links_to_manifest(self):
        manifest = _valid_manifest([_valid_entry()])
        summary = generate_summary(manifest)
        assert "dependency-review-exceptions.json" in summary


class TestRepositoryManifest:
    """Verify the repository's own manifest file is valid."""

    def test_repo_manifest_is_valid(self):
        repo_manifest = Path(".github/dependency-review-exceptions.json")
        if not repo_manifest.exists():
            pytest.skip("Repository manifest not present")
        with open(repo_manifest) as f:
            data = json.load(f)
        errors = validate_exceptions(data)
        assert errors == [], f"Repository manifest has validation errors: {errors}"

    def test_repo_manifest_has_entries(self):
        repo_manifest = Path(".github/dependency-review-exceptions.json")
        if not repo_manifest.exists():
            pytest.skip("Repository manifest not present")
        with open(repo_manifest) as f:
            data = json.load(f)
        assert len(data["exceptions"]) > 0, "Repository manifest should have at least one example entry"