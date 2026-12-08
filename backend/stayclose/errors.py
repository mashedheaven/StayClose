"""Domain errors, rendered by the API as {"error": {"code", "message"}}."""

from __future__ import annotations


class AppError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def not_found(what: str = "That") -> AppError:
    return AppError(404, "not_found", f"{what} couldn't be found.")
