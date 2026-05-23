"""Tests for AgentRuntime lifecycle management."""

import signal
import subprocess
import time

import pytest

from src.agent.runtime import AgentRuntime, RuntimeState


class TestAgentRuntimeStopTimeout:
    """Regression tests for issue #3224: Validate stop timeout before signaling."""

    @pytest.fixture
    def runtime(self):
        return AgentRuntime()

    @pytest.fixture
    def sleep_process_id(self):
        return "test_agent_sleep"

    def test_stop_with_negative_timeout_raises_before_signal(self, runtime, sleep_process_id):
        """A negative timeout must raise ValueError *before* any signal is sent."""
        runtime.start(sleep_process_id, ["sleep", "30"])
        assert runtime.is_running(sleep_process_id)

        # Patch send_signal to track whether it gets called.
        proc = runtime._processes[sleep_process_id]
        signals_sent = []
        original_send_signal = proc.send_signal

        def tracked_send_signal(sig):
            signals_sent.append(sig)
            original_send_signal(sig)

        proc.send_signal = tracked_send_signal

        with pytest.raises(ValueError, match="positive"):
            runtime.stop(sleep_process_id, timeout=-5)

        # The critical assertion: no signal should have been sent.
        assert len(signals_sent) == 0, (
            f"Expected 0 signals sent, got {len(signals_sent)}: {signals_sent}"
        )

    def test_stop_with_zero_timeout_raises_before_signal(self, runtime, sleep_process_id):
        """Zero timeout must also raise ValueError before any signal is sent."""
        runtime.start(sleep_process_id, ["sleep", "30"])
        assert runtime.is_running(sleep_process_id)

        proc = runtime._processes[sleep_process_id]
        signals_sent = []
        original_send_signal = proc.send_signal

        def tracked_send_signal(sig):
            signals_sent.append(sig)
            original_send_signal(sig)

        proc.send_signal = tracked_send_signal

        with pytest.raises(ValueError, match="positive"):
            runtime.stop(sleep_process_id, timeout=0)

        assert len(signals_sent) == 0, (
            f"Expected 0 signals sent, got {len(signals_sent)}: {signals_sent}"
        )

    def test_stop_with_positive_timeout_still_works(self, runtime, sleep_process_id):
        """Normal positive timeout stop should work correctly."""
        runtime.start(sleep_process_id, ["sleep", "30"])
        assert runtime.is_running(sleep_process_id)

        result = runtime.stop(sleep_process_id, timeout=1)
        assert result is True
        # Process is no longer running (it was terminated within the timeout).
        assert not runtime.is_running(sleep_process_id)

    def test_stop_negative_timeout_does_not_change_state(self, runtime, sleep_process_id):
        """A failed stop due to bad timeout must not alter the agent's state."""
        runtime.start(sleep_process_id, ["sleep", "30"])
        original_state = runtime.get_state(sleep_process_id)
        assert original_state == RuntimeState.RUNNING

        with pytest.raises(ValueError):
            runtime.stop(sleep_process_id, timeout=-1)

        # State must still be RUNNING — not STOPPING or STOPPED.
        assert runtime.get_state(sleep_process_id) == RuntimeState.RUNNING
        assert runtime.is_running(sleep_process_id)
