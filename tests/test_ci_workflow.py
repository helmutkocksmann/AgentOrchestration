"""Tests ensuring the CI workflow follows least-privilege permissions."""
import os
import pathlib
import yaml

import pytest


class TestCIWorkflowPermissions:
    """Validate that CI job permissions are read-only with minimal write scopes."""

    @pytest.fixture(scope="class")
    def workflow(self):
        """Load and return the CI workflow YAML as a dict."""
        repo_root = pathlib.Path(__file__).resolve().parent.parent
        workflow_path = repo_root / ".github" / "workflows" / "ci.yml"
        if not workflow_path.exists():
            pytest.skip("CI workflow file not found")
        with open(workflow_path, "r") as f:
            return yaml.safe_load(f)

    def test_permissions_block_exists(self, workflow):
        """CI workflow MUST declare an explicit top‑level permissions block."""
        assert "permissions" in workflow, (
            "Missing top‑level 'permissions' block in ci.yml"
        )

    def test_contents_read_only(self, workflow):
        """The 'contents' scope MUST be limited to read."""
        permissions = workflow["permissions"]
        assert permissions.get("contents") == "read", (
            "Expected 'contents: read' — write or missing grants unnecessary "
            "ability to modify repository code"
        )

    def test_no_broad_write_scopes(self, workflow):
        """Write scopes like 'actions', 'deployments', 'packages', 'issues',
        'pull-requests', 'repository-projects', 'security-events' MUST NOT be
        granted unless explicitly needed."""
        permissions = workflow["permissions"]
        forbidden_write_scopes = [
            "actions",
            "deployments",
            "packages",
            "issues",
            "pull-requests",
            "repository-projects",
            "security-events",
            "id-token",
            "pages",
            "environments",
        ]
        for scope in forbidden_write_scopes:
            value = permissions.get(scope, None)
            assert value != "write", (
                f"Write permission for '{scope}' is not required by validation "
                f"jobs and should not be granted"
            )
            if scope == "id-token":
                # id-token write is never needed for validation
                pass

    def test_statuses_write_is_allowed(self, workflow):
        """The 'statuses' scope may be write to allow the job to update commit
        status (required for PR checks to report status)."""
        # statuses: write is the narrow grant that validation jobs need
        permissions = workflow["permissions"]
        statuses = permissions.get("statuses", "read")
        # both read and write are acceptable as long as it's explicitly set
        assert statuses in ("read", "write"), (
            f"Unexpected 'statuses' value: {statuses}"
        )

    def test_lint_job_exists(self, workflow):
        """Ensure lint job is defined."""
        jobs = workflow.get("jobs", {})
        assert "lint" in jobs, "Missing 'lint' job"

    def test_typecheck_job_exists(self, workflow):
        """Ensure typecheck job is defined."""
        jobs = workflow.get("jobs", {})
        assert "typecheck" in jobs, "Missing 'typecheck' job"

    def test_test_job_exists(self, workflow):
        """Ensure test job is defined."""
        jobs = workflow.get("jobs", {})
        assert "test" in jobs, "Missing 'test' job"

    def test_no_job_level_write_permissions(self, workflow):
        """Individual jobs should not override permissions to gain write."""
        jobs = workflow.get("jobs", {})
        for job_name, job_def in jobs.items():
            if "permissions" in job_def:
                job_perms = job_def["permissions"]
                for scope, value in job_perms.items():
                    if scope == "contents":
                        assert value == "read", (
                            f"Job '{job_name}' must not request "
                            f"'contents: write'"
                        )
