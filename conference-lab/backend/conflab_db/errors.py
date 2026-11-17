"""Domain errors raised by conflab_db. Callers catch these, never sqlite3 errors."""


class ConflabError(Exception):
    """Base class for all conflab_db errors."""


class NotFound(ConflabError):
    """The requested row does not exist."""


class PermissionDenied(ConflabError):
    """The actor lacks the role needed for this action."""


class Conflict(ConflabError):
    """A uniqueness rule was violated (duplicate email, room code, ...)."""


class ValidationError(ConflabError):
    """Input breaks a schema or domain rule."""


class RateLimited(ConflabError):
    """The user asked for too much paid AI work in a short time."""


class AuthError(ConflabError):
    """Login failed. The message never says whether the email or the password was wrong."""
