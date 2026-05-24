#!/usr/bin/env python3
"""Validate the dependency review exception manifest.

Checks that every active exception in the manifest has:
  - A unique id
  - Owner and reason fields
  - An expiration date that has not passed
  - Complete dependency coordinates (name, version, ecosystem)
  - A review_decision matching 'allow_with_exception'

Emits a markdown review summary linking each override to its tracked record.

Usage:
    python scripts/validate_dependency_exceptions.py [--summary PATH]
"""

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

MANIFEST_PATH = Path(".github/dependency-review-exceptions.json")


def load_manifest(path: Path) -> dict:
    if not path.exists():
        print(f"ERROR: Exception manifest not found at {path}")
        sys.exit(1)
    with open(path) as f:
        return json.load(f)


def validate_exceptions(manifest: dict) -> list[str]:
    """Validate all entries in the exception manifest. Returns a list of error strings."""
    errors: list[str] = []

    if "exceptions" not in manifest:
        errors.append("Manifest missing top-level 'exceptions' key")
        return errors

    entries = manifest["exceptions"]
    seen_ids: set[str] = set()

    now = datetime.now(timezone.utc)

    for i, entry in enumerate(entries):
        prefix = f"Exception[{i}]"

        # Required: id
        exc_id = entry.get("id")
        if not exc_id:
            errors.append(f"{prefix}: missing required field 'id'")
        elif exc_id in seen_ids:
            errors.append(f"{prefix}: duplicate id '{exc_id}'")
        else:
            seen_ids.add(exc_id)

        # Required: owner
        owner = entry.get("owner")
        if not owner:
            errors.append(f"{prefix} (id={exc_id}): missing required field 'owner'")

        # Required: reason
        reason = entry.get("reason")
        if not reason:
            errors.append(f"{prefix} (id={exc_id}): missing required field 'reason'")

        # Required: expiration (must not be expired)
        expiration_str = entry.get("expiration")
        if not expiration_str:
            errors.append(f"{prefix} (id={exc_id}): missing required field 'expiration'")
        else:
            try:
                expiration = datetime.fromisoformat(expiration_str.replace("Z", "+00:00"))
                if expiration <= now:
                    errors.append(
                        f"{prefix} (id={exc_id}): expired on {expiration_str} — "
                        f"remove or renew this exception"
                    )
            except (ValueError, TypeError):
                errors.append(f"{prefix} (id={exc_id}): invalid expiration format '{expiration_str}'")

        # Required: dependency coordinates
        dep = entry.get("dependency", {})
        if not isinstance(dep, dict):
            errors.append(f"{prefix} (id={exc_id}): 'dependency' must be an object")
        else:
            for field in ("name", "version", "ecosystem"):
                if not dep.get(field):
                    errors.append(f"{prefix} (id={exc_id}): dependency missing '{field}'")

        # Required: review_decision
        decision = entry.get("review_decision")
        if decision != "allow_with_exception":
            errors.append(
                f"{prefix} (id={exc_id}): review_decision must be 'allow_with_exception', "
                f"got '{decision}'"
            )

    return errors


def generate_summary(manifest: dict) -> str:
    """Generate a markdown review summary linking each exception to its tracked record."""
    entries = manifest.get("exceptions", [])
    if not entries:
        return "# Dependency Review Exception Summary\n\nNo active exceptions.\n"

    lines = [
        "# Dependency Review Exception Summary\n",
        f"**Total exceptions tracked:** {len(entries)}\n",
        "| ID | Dependency | Version | Ecosystem | Owner | Severity | Expiration | Reason |",
        "|----|-----------|---------|-----------|-------|----------|------------|--------|",
    ]

    for entry in entries:
        dep = entry.get("dependency", {})
        lines.append(
            f"| {entry.get('id', '—')} "
            f"| {dep.get('name', '—')} "
            f"| {dep.get('version', '—')} "
            f"| {dep.get('ecosystem', '—')} "
            f"| {entry.get('owner', '—')} "
            f"| {entry.get('severity', '—')} "
            f"| {entry.get('expiration', '—')} "
            f"| {entry.get('reason', '—')} |"
        )

    lines.append("")
    lines.append("Each exception above is linked to its tracked manifest record in "
                  "`.github/dependency-review-exceptions.json`. "
                  "Expired entries will cause CI to fail until removed or renewed.\n")
    return "\n".join(lines)


def main() -> None:
    manifest = load_manifest(MANIFEST_PATH)
    errors = validate_exceptions(manifest)

    if errors:
        print("Dependency exception validation FAILED:")
        for err in errors:
            print(f"  - {err}")
        sys.exit(1)

    print("All dependency exceptions are valid and non-expired.")

    # Optionally write the summary
    summary_path = None
    for i, arg in enumerate(sys.argv):
        if arg == "--summary" and i + 1 < len(sys.argv):
            summary_path = Path(sys.argv[i + 1])

    summary = generate_summary(manifest)
    if summary_path:
        summary_path.parent.mkdir(parents=True, exist_ok=True)
        summary_path.write_text(summary)
        print(f"Review summary written to {summary_path}")
    else:
        print("\n" + summary)


if __name__ == "__main__":
    main()