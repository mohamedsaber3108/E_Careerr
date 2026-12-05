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


class AINotConfigured(AIGatewayError):
    """No usable route for this task."""
