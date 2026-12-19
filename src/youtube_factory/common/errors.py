"""Typed exception hierarchy. Messages must never contain secrets."""


class FactoryError(Exception):
    """Base error for the factory."""


class ConfigError(FactoryError):
    """Invalid or zero-cost-violating configuration."""


class PaidServiceBlocked(FactoryError):
    """A paid service/model was requested; zero-cost policy blocks it."""


class StorageError(FactoryError):
    """Git record store misuse (e.g. attempting to store media/secrets)."""


class ValidationIssue(FactoryError):
    """A record failed schema/ledger validation."""


class ProviderUnavailable(FactoryError):
    """External provider unreachable, quota-exhausted, or has no free model."""


class CredentialsMissing(FactoryError):
    """Required secret env var is absent (name only, never the value)."""
