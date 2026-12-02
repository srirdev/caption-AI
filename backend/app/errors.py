class ProcessingError(Exception):
    """An expected failure with a user-facing message and a stable error code."""

    def __init__(self, code: str, message: str, status_code: int = 400):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


class ProcessingCancelled(Exception):
    """Raised inside a job when it has been cancelled or abandoned."""
