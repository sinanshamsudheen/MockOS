"""code_exec application errors (mapped to problem+json by the shared handlers)."""

from mockos.shared.errors import ConflictError


class SessionNotActiveError(ConflictError):
    code = "session_not_active"
    title = "Session not active"


class WrongPhaseError(ConflictError):
    code = "wrong_phase"
    title = "Wrong phase"


class NoProblemAssignedError(ConflictError):
    code = "no_problem_assigned"
    title = "No problem assigned"
