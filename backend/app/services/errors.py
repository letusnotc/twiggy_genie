class CommerceError(Exception):
    """A business-rule refusal. `code` is stable (for agents/tests); `message` is for humans."""

    def __init__(self, code: str, message: str, status: int = 409) -> None:
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


def not_found(what: str) -> CommerceError:
    return CommerceError("not_found", f"{what} not found", 404)
