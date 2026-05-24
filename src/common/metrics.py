"""Metrics collection, reporting, and deployment label policy checks."""

import json
import time
from collections import defaultdict
from dataclasses import dataclass
from threading import Lock
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence

import yaml


DEFAULT_CARDINALITY_BUDGET = 100

DEFAULT_ALLOWED_LABEL_VALUES: Dict[str, Sequence[str]] = {
    "event_type": (
        "task_queued",
        "task_started",
        "task_completed",
        "task_failed",
        "worker_started",
        "worker_stopped",
        "worker_heartbeat",
    ),
    "task_status": ("queued", "running", "succeeded", "failed", "cancelled"),
    "worker_status": ("idle", "busy", "draining", "offline", "error"),
    "priority": ("low", "normal", "high", "critical"),
    "queue": ("default", "critical", "retry"),
    "outcome": ("success", "failure", "timeout", "cancelled"),
}

UNBOUNDED_LABEL_NAMES = {
    "agent_id",
    "attempt_id",
    "email",
    "hostname",
    "id",
    "ip",
    "job_id",
    "pod",
    "pod_name",
    "request_id",
    "session_id",
    "task_id",
    "trace_id",
    "user",
    "user_id",
    "uuid",
    "worker_id",
}


@dataclass(frozen=True)
class MetricsLabelViolation:
    """A rollout-blocking metrics label policy violation."""

    metric: str
    label: str
    reason: str

    def __str__(self) -> str:
        return f"{self.metric}.{self.label}: {self.reason}"


class MetricsLabelPolicy:
    """Policy used to gate deployment manifests before rollout."""

    def __init__(
        self,
        allowed_label_values: Optional[Mapping[str, Sequence[str]]] = None,
        cardinality_budget: int = DEFAULT_CARDINALITY_BUDGET,
    ):
        values = allowed_label_values or DEFAULT_ALLOWED_LABEL_VALUES
        self.allowed_label_values = {
            key: tuple(str(item) for item in value)
            for key, value in values.items()
        }
        self.cardinality_budget = cardinality_budget

    def allowed_values_for(self, label: str) -> Sequence[str]:
        return self.allowed_label_values.get(label, ())


class MetricsCollector:
    def __init__(self):
        self._lock = Lock()
        self._counters: Dict[str, int] = defaultdict(int)
        self._gauges: Dict[str, float] = {}
        self._histograms: Dict[str, List[float]] = defaultdict(list)
        self._timers: Dict[str, float] = {}

    def increment(self, metric: str, value: int = 1) -> None:
        with self._lock:
            self._counters[metric] += value

    def gauge(self, metric: str, value: float) -> None:
        with self._lock:
            self._gauges[metric] = value

    def observe(self, metric: str, value: float) -> None:
        with self._lock:
            self._histograms[metric].append(value)

    def start_timer(self, metric: str) -> None:
        with self._lock:
            self._timers[metric] = time.time()

    def stop_timer(self, metric: str) -> float:
        with self._lock:
            if metric in self._timers:
                duration = time.time() - self._timers.pop(metric)
                self._histograms[metric].append(duration)
                return duration
        return 0.0

    def snapshot(self) -> Dict:
        with self._lock:
            histograms = {
                key: {
                    "count": len(values),
                    "sum": sum(values),
                    "avg": sum(values) / len(values) if values else 0,
                }
                for key, values in self._histograms.items()
            }
            return {
                "counters": dict(self._counters),
                "gauges": dict(self._gauges),
                "histograms": histograms,
            }


def load_deployment_manifest(path: str) -> Mapping[str, Any]:
    """Load a JSON or YAML deployment manifest."""

    with open(path) as handle:
        if path.endswith(".json"):
            return json.load(handle)
        return yaml.safe_load(handle) or {}


def validate_deployment_metrics(
    manifest: Mapping[str, Any],
    policy: Optional[MetricsLabelPolicy] = None,
) -> List[MetricsLabelViolation]:
    """Validate all metrics definitions present in a deployment manifest."""

    return validate_metrics_labels(_extract_metrics(manifest), policy)


def validate_metrics_labels(
    metrics_definitions: Iterable[Mapping[str, Any]],
    policy: Optional[MetricsLabelPolicy] = None,
) -> List[MetricsLabelViolation]:
    """Return rollout-blocking violations for unbounded metric labels."""

    active_policy = policy or MetricsLabelPolicy()
    violations: List[MetricsLabelViolation] = []

    for metric in metrics_definitions:
        metric_name = str(
            metric.get("name") or metric.get("metric") or "metric"
        )
        for label_name, label_config in _iter_label_configs(metric):
            allowed_values = _allowed_values(label_name, label_config,
                                             active_policy)
            exception_approved = _has_approved_exception(label_config)

            if exception_approved:
                continue
            if not allowed_values:
                reason = "label is not bounded by allowed values"
                violations.append(MetricsLabelViolation(metric_name,
                                                        label_name,
                                                        reason))
                continue
            if len(allowed_values) > active_policy.cardinality_budget:
                reason = "allowed values exceed cardinality budget"
                violations.append(MetricsLabelViolation(metric_name,
                                                        label_name,
                                                        reason))
                continue
            explicit_values = _explicit_values(label_config)
            if _looks_unbounded(label_name) and not explicit_values:
                reason = (
                    "high-cardinality label needs explicit values or approval"
                )
                violations.append(MetricsLabelViolation(metric_name,
                                                        label_name,
                                                        reason))

    return violations


def _extract_metrics(manifest: Mapping[str, Any]) -> List[Mapping[str, Any]]:
    metrics_definitions: List[Mapping[str, Any]] = []

    for container in (
        manifest,
        _mapping_at(manifest, "observability"),
        _mapping_at(manifest, "deployment"),
        _mapping_at(manifest, "spec"),
    ):
        value = container.get("metrics") if container else None
        if isinstance(value, list):
            metrics_definitions.extend(
                item for item in value if isinstance(item, Mapping)
            )
        elif isinstance(value, Mapping):
            metrics_definitions.extend(_metrics_from_mapping(value))

    return metrics_definitions


def _metrics_from_mapping(value: Mapping[str, Any]) -> List[Mapping[str, Any]]:
    if "labels" in value:
        return [value]

    metrics_definitions: List[Mapping[str, Any]] = []
    for name, config in value.items():
        if isinstance(config, Mapping):
            merged = dict(config)
            merged.setdefault("name", name)
            metrics_definitions.append(merged)
    return metrics_definitions


def _iter_label_configs(metric: Mapping[str, Any]) -> Iterable[tuple]:
    labels = (
        metric.get("labels")
        or metric.get("metric_labels")
        or metric.get("attributes")
        or []
    )

    if isinstance(labels, Mapping):
        for name, config in labels.items():
            yield str(name), config
        return

    if isinstance(labels, list):
        for item in labels:
            if isinstance(item, str):
                yield item, {}
            elif isinstance(item, Mapping):
                name = item.get("name") or item.get("label") or item.get("key")
                if name:
                    yield str(name), item


def _allowed_values(
    label_name: str,
    label_config: Any,
    policy: MetricsLabelPolicy,
) -> Sequence[str]:
    explicit = _explicit_values(label_config)
    if explicit:
        return explicit
    return policy.allowed_values_for(label_name)


def _explicit_values(label_config: Any) -> Sequence[str]:
    if isinstance(label_config, (list, tuple, set)):
        return tuple(str(item) for item in label_config)
    if not isinstance(label_config, Mapping):
        return ()

    for key in ("allowed_values", "values", "enum", "allowed"):
        values = label_config.get(key)
        if isinstance(values, (list, tuple, set)):
            return tuple(str(item) for item in values)

    max_cardinality = label_config.get("max_cardinality")
    bounded = label_config.get("bounded") is True
    if bounded and isinstance(max_cardinality, int):
        return tuple(str(index) for index in range(max_cardinality))
    return ()


def _has_approved_exception(label_config: Any) -> bool:
    if not isinstance(label_config, Mapping):
        return False

    if label_config.get("approved_by") and label_config.get("reason"):
        return True

    for key in ("approved_exception", "owner_approval", "exception"):
        exception = label_config.get(key)
        if isinstance(exception, str):
            return bool(exception.strip())
        if isinstance(exception, Mapping):
            approver = exception.get("approved_by") or exception.get("owner")
            return bool(approver and exception.get("reason"))

    return False


def _looks_unbounded(label_name: str) -> bool:
    normalized = label_name.lower().replace("-", "_")
    return (
        normalized in UNBOUNDED_LABEL_NAMES
        or normalized.endswith("_id")
        or normalized.endswith("_uuid")
        or normalized.endswith("_hash")
    )


def _mapping_at(value: Mapping[str, Any], key: str) -> Mapping[str, Any]:
    nested = value.get(key)
    return nested if isinstance(nested, Mapping) else {}


metrics = MetricsCollector()

# 2019-01-01T14:07:11 update

# 2019-02-19T09:42:37 update

# 2019-02-20T11:46:45 update

# 2019-03-19T17:25:17 update

# 2019-05-16T12:48:17 update

# 2019-06-20T11:04:52 update

# 2019-06-26T17:33:14 update

# 2019-08-12T17:10:36 update

# 2019-09-05T16:31:08 update

# 2019-09-16T12:13:09 update

# 2019-10-03T16:54:10 update

# 2019-11-09T14:31:15 update

# 2019-12-04T10:29:27 update

# 2020-02-28T17:05:55 update

# 2020-03-11T18:08:46 update

# 2020-04-15T15:24:15 update

# 2020-08-05T14:37:18 update

# 2020-08-07T15:39:54 update

# 2020-10-23T08:52:37 update

# 2020-11-02T14:44:36 update

# 2020-11-11T10:56:55 update

# 2020-11-25T14:04:17 update

# 2021-03-08T08:49:42 update

# 2021-03-17T16:07:48 update

# 2021-06-11T15:34:00 update

# 2021-06-28T20:31:01 update

# 2021-07-14T18:16:02 update

# 2021-08-30T09:47:24 update

# 2021-10-19T13:43:46 update

# 2021-10-21T16:07:56 update

# 2021-12-27T08:18:40 update

# 2022-03-09T16:48:09 update

# 2022-03-29T10:51:15 update

# 2022-05-19T09:07:00 update

# 2022-06-08T15:24:11 update

# 2022-08-17T08:23:02 update

# 2022-08-20T16:37:39 update

# 2022-12-07T15:19:57 update

# 2022-12-26T11:59:00 update

# 2023-01-26T20:15:04 update

# 2023-02-01T10:10:52 update

# 2023-05-04T11:13:12 update

# 2023-07-06T08:27:57 update

# 2023-07-24T12:34:13 update

# 2023-08-31T15:00:03 update

# 2023-09-16T20:55:20 update

# 2023-12-08T16:55:55 update

# 2024-01-04T15:47:36 update

# 2024-01-05T14:46:16 update

# 2024-04-08T10:08:30 update

# 2024-04-08T20:31:02 update

# 2024-08-13T17:18:11 update

# 2024-09-13T08:11:06 update

# 2024-12-06T11:42:59 update

# 2025-02-03T11:41:46 update

# 2025-03-22T09:28:10 update

# 2025-04-06T11:12:26 update

# 2025-04-09T13:39:45 update

# 2025-08-07T15:56:14 update

# 2025-08-20T10:41:17 update

# 2025-10-16T17:51:05 update

# 2025-10-16T14:29:07 update

# 2025-12-05T13:05:17 update

# 2025-12-12T09:49:47 update

# 2025-12-19T13:59:03 update

# 2026-01-13T16:00:24 update

# 2026-02-05T14:23:35 update

# 2026-03-13T08:25:05 update

# 2026-04-23T12:24:44 update

# 2026-05-18T20:56:34 update
