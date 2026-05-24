import sys

import pytest

from src.cli.main import cli


def test_deploy_blocks_unbounded_metric_labels(tmp_path, monkeypatch, capsys):
    manifest = tmp_path / "agent.yaml"
    manifest.write_text(
        "observability:\n"
        "  metrics:\n"
        "    - name: task_events_total\n"
        "      labels:\n"
        "        event_type:\n"
        "          allowed_values:\n"
        "            - task_started\n"
        "            - task_completed\n"
        "        task_id: {}\n"
    )
    monkeypatch.setattr(sys, "argv", ["ao", "deploy", str(manifest)])

    with pytest.raises(SystemExit) as excinfo:
        cli()

    stderr = capsys.readouterr().err
    assert excinfo.value.code == 2
    assert "Deploy blocked" in stderr
    assert "task_events_total.task_id" in stderr


def test_deploy_allows_bounded_metric_labels(tmp_path, monkeypatch, capsys):
    manifest = tmp_path / "agent.yaml"
    manifest.write_text(
        "observability:\n"
        "  metrics:\n"
        "    - name: task_events_total\n"
        "      labels:\n"
        "        event_type:\n"
        "          allowed_values:\n"
        "            - task_started\n"
        "            - task_completed\n"
    )
    monkeypatch.setattr(sys, "argv", ["ao", "deploy", str(manifest)])

    cli()

    stdout = capsys.readouterr().out
    assert "Deploying agent from manifest" in stdout
