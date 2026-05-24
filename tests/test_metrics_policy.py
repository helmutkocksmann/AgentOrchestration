import pytest

from src.common.metrics import validate_deployment_metrics
from src.common.metrics import validate_metrics_labels


def test_metrics_label_policy_allows_documented_values():
    violations = validate_metrics_labels([
        {
            "name": "task_events_total",
            "labels": {
                "event_type": {
                    "allowed_values": [
                        "task_queued",
                        "task_started",
                        "task_completed",
                        "task_failed",
                    ],
                },
                "task_status": {
                    "allowed_values": [
                        "queued",
                        "running",
                        "succeeded",
                        "failed",
                    ],
                },
            },
        }
    ])

    assert violations == []


def test_metrics_label_policy_blocks_unbounded_task_id():
    violations = validate_metrics_labels([
        {
            "name": "task_events_total",
            "labels": {
                "event_type": ["task_started", "task_completed"],
                "task_id": {},
            },
        }
    ])

    assert len(violations) == 1
    assert violations[0].label == "task_id"
    assert "bounded" in violations[0].reason


def test_metrics_label_policy_allows_owner_approved_exception():
    violations = validate_metrics_labels([
        {
            "name": "task_events_total",
            "labels": {
                "task_id": {
                    "approved_exception": {
                        "approved_by": "observability-owner",
                        "reason": "sampled debug rollout",
                    },
                },
            },
        }
    ])

    assert violations == []


def test_deployment_metrics_reads_observability_block():
    manifest = {
        "observability": {
            "metrics": [
                {
                    "name": "worker_events_total",
                    "labels": {
                        "worker_id": {},
                    },
                }
            ]
        }
    }

    violations = validate_deployment_metrics(manifest)

    assert len(violations) == 1
    assert violations[0].metric == "worker_events_total"


def test_deployment_metrics_blocks_values_over_budget():
    values = [f"worker-{index}" for index in range(101)]
    violations = validate_metrics_labels([
        {
            "name": "worker_events_total",
            "labels": {"worker_pool": {"allowed_values": values}},
        }
    ])

    assert len(violations) == 1
    assert "budget" in violations[0].reason


@pytest.mark.parametrize("label", ["request_id", "trace_uuid", "payload_hash"])
def test_unbounded_label_name_patterns_are_blocked(label):
    violations = validate_metrics_labels([
        {"name": "task_events_total", "labels": {label: {}}}
    ])

    assert len(violations) == 1
