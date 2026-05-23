"""Tests for AgentSandbox resource limits."""
import pytest
from src.agent.sandbox import ResourceLimits, AgentSandbox


class TestSandboxDiskLimits:
    """Issue #2992: Enforce disk_mb or fail when provided."""

    def test_disk_mb_raises_not_implemented(self):
        """apply_limits should raise NotImplementedError when disk_mb is set."""
        sandbox = AgentSandbox()
        agent_id = "test-agent"
        sandbox.create(agent_id)
        limits = ResourceLimits(cpu_time=60, memory_mb=512, disk_mb=100)

        with pytest.raises(NotImplementedError, match="Disk quota enforcement"):
            sandbox.apply_limits(agent_id, limits)

    def test_disk_mb_none_allows_other_limits(self):
        """apply_limits should proceed normally when disk_mb is None."""
        sandbox = AgentSandbox()
        agent_id = "test-agent-none"
        sandbox.create(agent_id)
        limits = ResourceLimits(cpu_time=60, memory_mb=512, disk_mb=None)

        # Should not raise
        sandbox.apply_limits(agent_id, limits)

    def test_cpu_and_memory_limits_still_work(self):
        """CPU and memory limits should still be applied when disk_mb is None."""
        sandbox = AgentSandbox()
        agent_id = "test-agent-cpu"
        sandbox.create(agent_id)
        limits = ResourceLimits(cpu_time=30, memory_mb=256, disk_mb=None)

        # Should not raise
        sandbox.apply_limits(agent_id, limits)
