from dataclasses import dataclass


@dataclass(frozen=True)
class OperationResult:
    message: str
    confirmed: bool
