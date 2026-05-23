"""Standalone regression test for issue #3254: Store cancellation results for executions."""
import asyncio
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from src.agent.executor import AgentExecutor


async def _slow_handler(agent_id, task):
    """Handler that sleeps long enough to allow cancellation."""
    await asyncio.sleep(5)
    return {"done": True}


async def _fast_handler(agent_id, task):
    return {"done": True, "agent": agent_id, "task": task}


async def _failing_handler(agent_id, task):
    raise ValueError("boom")


async def test_cancellation_stores_result():
    """Regression test: Cancelled executions MUST store a terminal result."""
    executor = AgentExecutor()
    task_def = {"id": "task-1", "type": "test"}

    # Launch execute in background so we can cancel mid-flight
    exec_task = asyncio.create_task(
        executor.execute("agent-1", task_def, _slow_handler)
    )

    # Give it time to start
    await asyncio.sleep(0.01)

    # Find the execution_id by looking at active tasks
    exec_id = list(executor._active_tasks.keys())[0]

    cancelled = executor.cancel(exec_id)
    assert cancelled is True, f"cancel() should return True, but got {cancelled}"

    # Wait for the cancellation to propagate and execute() to return
    try:
        await exec_task
    except asyncio.CancelledError:
        pass  # Expected — execute re-raises CancelledError

    await asyncio.sleep(0.01)

    result = executor.get_result(exec_id)
    assert result is not None, "FAIL: Cancellation result is None — polling clients would wait forever"
    assert result.get("status") == "cancelled", f"FAIL: Expected status='cancelled', got {result.get('status')}"
    assert result.get("execution_id") == exec_id
    assert result.get("agent_id") == "agent-1"
    assert result.get("task_id") == "task-1"
    assert "timestamp" in result
    print("PASS: test_cancellation_stores_result")


async def test_cancel_nonexistent():
    executor = AgentExecutor()
    assert executor.cancel("nonexistent-id") is False
    print("PASS: test_cancel_nonexistent")


async def test_normal_execution_stores_result():
    executor = AgentExecutor()
    task_def = {"id": "task-2", "type": "test"}
    exec_id = await executor.execute("agent-1", task_def, _fast_handler)

    result = executor.get_result(exec_id)
    assert result is not None
    assert result.get("result", {}).get("done") is True
    print("PASS: test_normal_execution_stores_result")


async def test_error_execution_stores_error():
    executor = AgentExecutor()
    task_def = {"id": "task-3", "type": "test"}
    exec_id = await executor.execute("agent-1", task_def, _failing_handler)

    result = executor.get_result(exec_id)
    assert result is not None
    assert "error" in result
    assert "boom" in result["error"]
    print("PASS: test_error_execution_stores_error")


async def test_cancel_already_completed():
    executor = AgentExecutor()
    task_def = {"id": "task-4", "type": "test"}
    exec_id = await executor.execute("agent-1", task_def, _fast_handler)

    assert executor.cancel(exec_id) is False  # Already done
    result = executor.get_result(exec_id)
    assert result is not None
    assert result.get("result", {}).get("done") is True
    print("PASS: test_cancel_already_completed")


async def test_cancellation_result_is_stable_on_poll():
    executor = AgentExecutor()
    task_def = {"id": "task-5", "type": "test"}

    exec_task = asyncio.create_task(
        executor.execute("agent-1", task_def, _slow_handler)
    )
    await asyncio.sleep(0.01)
    exec_id = list(executor._active_tasks.keys())[0]

    executor.cancel(exec_id)
    try:
        await exec_task
    except asyncio.CancelledError:
        pass
    await asyncio.sleep(0.01)

    for i in range(3):
        result = executor.get_result(exec_id)
        assert result is not None, f"Poll {i}: result is None"
        assert result.get("status") == "cancelled", f"Poll {i}: status is {result.get('status')}"
    print("PASS: test_cancellation_result_is_stable_on_poll")


async def test_shutdown_cancels_active_and_stores_results():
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
        assert result is not None, f"FAIL: Shutdown must store result for {eid}"
        assert result.get("status") == "cancelled"
    print("PASS: test_shutdown_cancels_active_and_stores_results")


async def main():
    tests = [
        test_cancellation_stores_result,
        test_cancel_nonexistent,
        test_normal_execution_stores_result,
        test_error_execution_stores_error,
        test_cancel_already_completed,
        test_cancellation_result_is_stable_on_poll,
        test_shutdown_cancels_active_and_stores_results,
    ]
    failed = 0
    for test_fn in tests:
        try:
            await test_fn()
        except AssertionError as e:
            print(f"FAIL: {test_fn.__name__}: {e}")
            failed += 1
        except Exception as e:
            import traceback
            traceback.print_exc()
            print(f"ERROR: {test_fn.__name__}: {type(e).__name__}: {e}")
            failed += 1

    print(f"\n{'='*50}")
    print(f"Results: {len(tests) - failed}/{len(tests)} passed")
    if failed:
        print(f"{failed} test(s) failed")
        sys.exit(1)
    else:
        print("All tests passed!")
        sys.exit(0)


if __name__ == "__main__":
    asyncio.run(main())
