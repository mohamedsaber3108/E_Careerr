"""Errors raised by the AI gateway. Messages never contain a key."""


class AIGatewayError(Exception):
    pass


class AIProviderError(AIGatewayError):
    """The provider refused or failed. `retryable` tells the retry loop whether another try can help."""

    def __init__(self, message: str, *, retryable: bool = False, status: int | None = None):
        super().__init__(message)
        self.retryable = retryable
        self.status = status


class AIBudgetExceeded(AIGatewayError):
    def __init__(self, scope: str, limit: str):
        super().__init__(f"AI budget reached ({scope}, limit {limit} USD)")
        self.scope = scope


class AIPIIBlocked(AIGatewayError):
    """No-PII mode is on and the text still holds an email or phone after redaction. The text is never in the message."""

    def __init__(self, kind: str = "contact"):
        super().__init__(f"AI call refused: no-PII mode is on and the text still contains a {kind}.")


class AINotConfigured(AIGatewayError):
    """No usable route for this task."""
