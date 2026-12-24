"""Minimal role-based access control for agent requests."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class IdentityError(PermissionError):
    """Raised when an identity or permission is invalid."""


class Role(StrEnum):
    USER = "user"
    MANAGER = "manager"
    ADMIN = "admin"


@dataclass(frozen=True)
class Principal:
    subject: str
    role: Role

    def __post_init__(self) -> None:
        if not self.subject.strip():
            raise IdentityError("subject is required")


class AccessController:
    """Deny-by-default permission checks for tools and knowledge tags."""

    _ROLE_PERMISSIONS = {
        Role.USER: frozenset({"knowledge:public", "tool:read", "tool:workspace_write"}),
        Role.MANAGER: frozenset(
            {
                "knowledge:public",
                "knowledge:internal",
                "tool:read",
                "tool:workspace_write",
                "tool:write",
            }
        ),
        Role.ADMIN: frozenset(
            {
                "knowledge:public",
                "knowledge:internal",
                "knowledge:restricted",
                "tool:read",
                "tool:workspace_write",
                "tool:write",
            }
        ),
    }

    def __init__(self, principal: Principal) -> None:
        self.principal = principal

    def allows(self, permission: str) -> bool:
        return permission.strip() in self._ROLE_PERMISSIONS[self.principal.role]

    def require(self, permission: str) -> None:
        if not self.allows(permission):
            raise IdentityError(f"role {self.principal.role.value} is not allowed: {permission}")

    def require_tool(self, tool_name: str) -> None:
        """Require the least privilege needed by a registered tool category."""

        permission = "tool:workspace_write" if tool_name == "write_artifact" else "tool:read"
        self.require(permission)

    def allowed_knowledge_tags(self) -> frozenset[str]:
        return frozenset(
            permission.removeprefix("knowledge:")
            for permission in self._ROLE_PERMISSIONS[self.principal.role]
            if permission.startswith("knowledge:")
        )


__all__ = ["AccessController", "IdentityError", "Principal", "Role"]
