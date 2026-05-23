import asyncio
import pytest
from src.agent.executor import AgentExecutor


async def _slow_handler(agent_id, task):
    """Handler that sleeps long enough to allow cancellation."""
    await asyncio.sleep(5)
    return {"done": True}


async def _fast_handler(agent_id, task):
    return {"done": True, "agent": agent_id, "task": task}


async def _failing_handler(agent_id, task):
    raise ValueError("boom")


class TestAgentExecutor:
    def setup_method(self):
        self.executor = AgentExecutor()

    @pytest.mark.asyncio
    async def test_cancellation_stores_result(self):
        """Cancelled executions MUST store a terminal cancellation result (issue #3254)."""
        task_def = {"id": "task-1", "type": "test"}

        exec_task = asyncio.create_task(
            self.executor.execute("agent-1", task_def, _slow_handler)
        )
        await asyncio.sleep(0.01)
        exec_id = list(self.executor._active_tasks.keys())[0]

        cancelled = self.executor.cancel(exec_id)
        assert cancelled is True

        try:
            await exec_task
        except asyncio.CancelledError:
            pass

        await asyncio.sleep(0.01)

        result = self.executor.get_result(exec_id)
        assert result is not None, "Cancellation result must not be None"
        assert result.get("status") == "cancelled"
        assert result.get("execution_id") == exec_id
        assert result.get("agent_id") == "agent-1"
        assert result.get("task_id") == "task-1"
        assert "timestamp" in result

    @pytest.mark.asyncio
    async def test_cancel_nonexistent_returns_false(self):
        assert self.executor.cancel("nonexistent-id") is False

    @pytest.mark.asyncio
    async def test_normal_execution_stores_result(self):
        task_def = {"id": "task-2", "type": "test"}
        exec_id = await self.executor.execute("agent-1", task_def, _fast_handler)

        result = self.executor.get_result(exec_id)
        assert result is not None
        assert result.get("result", {}).get("done") is True

    @pytest.mark.asyncio
    async def test_error_execution_stores_error(self):
        task_def = {"id": "task-3", "type": "test"}
        exec_id = await self.executor.execute("agent-1", task_def, _failing_handler)

        result = self.executor.get_result(exec_id)
        assert result is not None
        assert "error" in result
        assert "boom" in result["error"]

    @pytest.mark.asyncio
    async def test_cancel_already_completed_returns_false(self):
        task_def = {"id": "task-4", "type": "test"}
        exec_id = await self.executor.execute("agent-1", task_def, _fast_handler)

        assert self.executor.cancel(exec_id) is False
        result = self.executor.get_result(exec_id)
        assert result is not None
        assert result.get("result", {}).get("done") is True

    @pytest.mark.asyncio
    async def test_cancellation_result_is_stable_on_poll(self):
        task_def = {"id": "task-5", "type": "test"}

        exec_task = asyncio.create_task(
            self.executor.execute("agent-1", task_def, _slow_handler)
        )
        await asyncio.sleep(0.01)
        exec_id = list(self.executor._active_tasks.keys())[0]

        self.executor.cancel(exec_id)
        try:
            await exec_task
        except asyncio.CancelledError:
            pass
        await asyncio.sleep(0.01)

        for i in range(3):
            result = self.executor.get_result(exec_id)
            assert result is not None, f"Poll {i}: result is None"
            assert result.get("status") == "cancelled"

    @pytest.mark.asyncio
    async def test_shutdown_cancels_active_and_stores_results(self):
        executor = AgentExecutor(max_concurrent=10)
        task_defs = [{"id": f"task-shutdown-{i}", "type": "test"} for i in range(3)]

        exec_tasks = []
        for i, td in enumerate(task_defs):
            exec_tasks.append(
                asyncio.create_task(executor.execute(f"agent-{i}", td, _slow_handler))
            )
        await asyncio.sleep(0.01)
        exec_ids = list(executor._active_tasks.keys())

        await executor.shutdown()
        await asyncio.sleep(0.01)

        for eid in exec_ids:
            result = executor.get_result(eid)
            assert result is not None, f"Shutdown must store result for {eid}"
            assert result.get("status") == "cancelled"
