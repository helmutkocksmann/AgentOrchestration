"""Retention exception governance — owner, reason, expiry, and review metadata."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, List, Optional
from uuid import uuid4


class RetentionExceptionError(ValueError):
    """Raised when a retention exception violates governance rules."""


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _validate_timezone_aware(dt: datetime, name: str) -> datetime:
    """Ensure a datetime is timezone-aware; convert to UTC if needed."""
    if dt.tzinfo is None:
        raise RetentionExceptionError(f"{name} must be timezone-aware")
    return dt.astimezone(timezone.utc)


def _validate_non_empty(value: Optional[str], name: str) -> str:
    """Ensure a string value is present and non-blank."""
    if value is None or not value.strip():
        raise RetentionExceptionError(f"{name} is required and must be non-empty")
    return value.strip()


@dataclass(frozen=True)
class RetentionException:
    """A single retention exception with full governance metadata."""

    artifact_category: str
    owner: str
    reason: str
    expires_at: datetime
    review_at: datetime
    exception_id: str = field(default_factory=lambda: str(uuid4()))
    created_at: datetime = field(default_factory=_now_utc)

    def __post_init__(self):
        # Validate all fields at construction time
        object.__setattr__(self, "owner", _validate_non_empty(self.owner, "owner"))
        object.__setattr__(self, "reason", _validate_non_empty(self.reason, "reason"))
        object.__setattr__(
            self, "artifact_category",
            _validate_non_empty(self.artifact_category, "artifact_category"),
        )
        object.__setattr__(
            self, "expires_at",
            _validate_timezone_aware(self.expires_at, "expires_at"),
        )
        object.__setattr__(
            self, "review_at",
            _validate_timezone_aware(self.review_at, "review_at"),
        )
        object.__setattr__(
            self, "created_at",
            _validate_timezone_aware(self.created_at, "created_at"),
        )

    def validate(self, now: Optional[datetime] = None) -> "RetentionException":
        """Validate this exception against governance rules.

        Raises RetentionExceptionError if the exception has expired or
        the review date falls after expiration.
        """
        reference = _validate_timezone_aware(now or _now_utc(), "now")
        if self.expires_at <= reference:
            raise RetentionExceptionError(
                f"retention exception {self.exception_id} has expired"
            )
        if self.review_at > self.expires_at:
            raise RetentionExceptionError(
                f"retention exception {self.exception_id}: "
                f"review date must not be after expiration"
            )
        return self


class RetentionExceptionRegistry:
    """Registry for retention exceptions with governance validation."""

    def __init__(self) -> None:
        self._exceptions: Dict[str, RetentionException] = {}

    def add(
        self,
        artifact_category: str,
        owner: str,
        reason: str,
        expires_at: datetime,
        review_at: datetime,
        exception_id: Optional[str] = None,
        now: Optional[datetime] = None,
    ) -> RetentionException:
        """Add a new retention exception with full governance metadata.

        All fields are required. Validates immediately that the exception
        is not already expired and the review date is before expiration.
        Pass ``now`` to use a fixed reference time (useful for tests).
        """
        exc = RetentionException(
            artifact_category=artifact_category,
            owner=owner,
            reason=reason,
            expires_at=expires_at,
            review_at=review_at,
            exception_id=exception_id or str(uuid4()),
        )
        exc.validate(now=now)
        self._exceptions[exc.exception_id] = exc
        return exc

    def validate_governance(
        self, now: Optional[datetime] = None
    ) -> List[RetentionException]:
        """Validate all registered exceptions against governance rules.

        Returns the list of valid exceptions. Raises RetentionExceptionError
        if any exception has expired or has invalid metadata.
        """
        valid = list(self._exceptions.values())
        for exc in valid:
            exc.validate(now=now)
        return valid

    def active_report_by_owner(
        self, now: Optional[datetime] = None
    ) -> Dict[str, List[Dict[str, str]]]:
        """Group active (non-expired) exceptions by owner.

        Returns a dict keyed by owner name, each value is a sorted list
        of exception summary dicts.
        """
        reference = _validate_timezone_aware(now or _now_utc(), "now")
        report: Dict[str, List[Dict[str, str]]] = {}
        for exc in self._exceptions.values():
            exc.validate(now=reference)
            report.setdefault(exc.owner, []).append(
                {
                    "exception_id": exc.exception_id,
                    "artifact_category": exc.artifact_category,
                    "reason": exc.reason,
                    "expires_at": exc.expires_at.isoformat(),
                    "review_at": exc.review_at.isoformat(),
                }
            )
        # Sort each owner's exceptions by expiry then ID
        for entries in report.values():
            entries.sort(key=lambda e: (e["expires_at"], e["exception_id"]))
        return dict(sorted(report.items()))
