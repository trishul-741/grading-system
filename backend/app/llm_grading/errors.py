"""Bounded, safe failures; raw provider payloads never cross this boundary."""


class ProviderError(Exception):
    def __init__(self, category: str, safe_message: str, retryable: bool = False):
        super().__init__(safe_message)
        self.category = category
        self.safe_message = safe_message
        self.retryable = retryable


class ValidationFailure(Exception):
    category = "INVALID_RESPONSE"
    safe_message = "The model response did not satisfy the trusted grading contract."

    def __init__(self):
        super().__init__(self.safe_message)
