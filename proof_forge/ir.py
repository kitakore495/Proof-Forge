"""Structured integer IR. Locations are one-based source lines."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Expr:
    line: int
    op: str
    args: tuple[Expr, ...] = ()
    value: str | int | None = None

    def __str__(self):
        if not self.args:
            return str(self.value)
        if len(self.args) == 1:
            return f"({self.op} {self.args[0]})"
        return "(" + f" {self.op} ".join(map(str, self.args)) + ")"


@dataclass(frozen=True)
class Assign:
    line: int
    target: str
    value: Expr


@dataclass(frozen=True)
class Branch:
    line: int
    condition: Expr
    yes: tuple[Statement, ...]
    no: tuple[Statement, ...]


@dataclass(frozen=True)
class While:
    line: int
    condition: Expr
    body: tuple[Statement, ...]


Statement = Assign | Branch | While


@dataclass(frozen=True)
class Function:
    name: str
    params: tuple[str, ...]
    body: tuple[Statement, ...]
    result: Expr
    return_line: int

    def listing(self) -> str:
        lines = [f"FUNCTION {self.name}({', '.join(self.params)})"]

        def emit(block, indent):
            for stmt in block:
                prefix = f"L{stmt.line:<3} {indent}"
                if isinstance(stmt, Assign):
                    lines.append(f"{prefix}SET {stmt.target} <- {stmt.value}")
                elif isinstance(stmt, Branch):
                    lines.append(f"{prefix}IF {stmt.condition}")
                    emit(stmt.yes, indent + "  ")
                    if stmt.no:
                        lines.append(f"     {indent}ELSE")
                        emit(stmt.no, indent + "  ")
                else:
                    lines.append(f"{prefix}WHILE {stmt.condition}")
                    emit(stmt.body, indent + "  ")

        emit(self.body, "")
        lines.append(f"L{self.return_line:<3} RETURN {self.result}")
        return "\n".join(lines)
