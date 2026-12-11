"""Bounded, safe failures; raw provider payloads never cross this boundary."""


class ProviderError(Exception):
    def __init__(self, category: str, safe_message: str, retryable: bool = False,
                 retry_after_seconds: float | None = None, *, http_status: int | None = None,
                 request_id: str | None = None, quota: dict | None = None,
                 usage: dict | None = None, response_sha256: str | None = None):
        super().__init__(safe_message)
        self.category = category
        self.safe_message = safe_message
        self.retryable = retryable
        self.retry_after_seconds = retry_after_seconds
        self.http_status = http_status
        self.request_id = request_id
        self.quota = quota
        self.usage = usage
        self.response_sha256 = response_sha256


class ValidationFailure(Exception):
    category = "INVALID_RESPONSE"
    safe_message = "The model response did not satisfy the trusted grading contract."

    def __init__(self):
        super().__init__(self.safe_message)
