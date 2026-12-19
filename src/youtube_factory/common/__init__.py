"""Shared utilities: errors, logging/redaction, slugs, statuses."""

from enum import StrEnum


class Status(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    BLOCKED = "blocked"
    WAITING_FOR_QUOTA = "waiting_for_quota"
    WAITING_FOR_CREDENTIALS = "waiting_for_credentials"
    AWAITING_APPROVAL = "awaiting_approval"
    PARTIALLY_PUBLISHED = "partially_published"


__all__ = ["Status"]
