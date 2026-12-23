"""The error codes every driver uses (the text for the user comes from the driver's strings)."""

ERROR_CODES = ("unreachable", "auth_failed", "not_paired", "busy", "unsupported", "invalid_value", "timeout",
               "protocol_error", "wrong_key",  # wrong_key: a key that no longer fits (paired again)
               # A maker's account: it sent a code (e-mail, SMS) to type in; it asks for a captcha first; the device
               # is not in the account given.
               "verify_code", "captcha_needed", "not_in_account")


class DriverError(Exception):
    """A failure a driver reports with one of the common codes; `detail` is for the log, never for the user."""

    def __init__(self, code, detail=""):
        if code not in ERROR_CODES:
            raise ValueError("Unknown driver error code: %r" % (code,))
        super().__init__("%s: %s" % (code, detail) if detail else code)
        self.code = code
        self.detail = detail
