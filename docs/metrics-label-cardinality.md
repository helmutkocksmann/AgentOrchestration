# Metrics Label Cardinality Policy

Deployment manifests may declare metrics under `metrics`,
`observability.metrics`, `deployment.metrics`, or `spec.metrics`. The deploy
command checks those declarations before rollout so a release cannot introduce
unbounded labels that would increase observability cost or slow queries.

## Allowed shared label values

Use these bounded labels for task and worker events whenever possible:

| Label | Allowed values |
| --- | --- |
| `event_type` | `task_queued`, `task_started`, `task_completed`, `task_failed`, `worker_started`, `worker_stopped`, `worker_heartbeat` |
| `task_status` | `queued`, `running`, `succeeded`, `failed`, `cancelled` |
| `worker_status` | `idle`, `busy`, `draining`, `offline`, `error` |
| `priority` | `low`, `normal`, `high`, `critical` |
| `queue` | `default`, `critical`, `retry` |
| `outcome` | `success`, `failure`, `timeout`, `cancelled` |

Any new label must either list its bounded `allowed_values` or carry an
owner-approved exception.

## Blocked labels

Labels such as `task_id`, `worker_id`, `user_id`, `request_id`, `session_id`,
`trace_id`, and other `*_id`, `*_uuid`, or `*_hash` values are treated as
unbounded unless they provide explicit allowed values. Without an approved
exception, they block `ao deploy` before rollout.

## Approved exception format

Use an exception only when the owner accepts the observability cost and query
impact:

```yaml
observability:
  metrics:
    - name: task_events_total
      labels:
        event_type:
          allowed_values:
            - task_queued
            - task_started
            - task_completed
            - task_failed
        task_id:
          approved_exception:
            approved_by: observability-owner
            reason: sampled debug rollout for incident response
```

The exception must include both an approver and a reason. Otherwise the deploy
check fails.

## Example safe manifest

```yaml
observability:
  metrics:
    - name: worker_events_total
      labels:
        event_type:
          allowed_values:
            - worker_started
            - worker_stopped
            - worker_heartbeat
        worker_status:
          allowed_values:
            - idle
            - busy
            - offline
```
