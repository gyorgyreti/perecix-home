class ApiFailure(Exception):
    """A refused request with its HTTP status, a machine-readable code and optional field errors."""

    def __init__(self, status, code, message, errors=None, hint=None):
        super().__init__(message)
        self.status, self.code, self.errors, self.hint = status, code, errors, hint

    def body(self):
        body = {"error": str(self), "code": self.code}
        if self.errors:
            body["errors"] = self.errors
        if self.hint:  # an account's check: where the maker sent its code, or its captcha's picture
            body["hint"] = self.hint
        return body
