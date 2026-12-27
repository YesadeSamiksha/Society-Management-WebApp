from dataclasses import dataclass
from typing import Dict, FrozenSet, Optional, Tuple
from bson import ObjectId

# Canonical Roles
ROLE_PLATFORM_ADMIN = "PLATFORM_ADMIN"
ROLE_SOCIETY_ADMIN = "SOCIETY_ADMIN"
ROLE_COMMITTEE_MEMBER = "COMMITTEE_MEMBER"
ROLE_ACCOUNTANT = "ACCOUNTANT"
ROLE_STAFF = "STAFF"
ROLE_RESIDENT = "RESIDENT"

ALL_PERMISSIONS: FrozenSet[str] = frozenset({
    "societies:create",
    "societies:read",
    "societies:update",
    "society_structure:read",
    "society_structure:write",
    "staff:read",
    "staff:write",
    "vendors:read",
    "vendors:write",
    "flats:read",
    "flats:write",
    "residents:read",
    "residents:write",
    "billing:read",
    "billing:write",
    "billing:config:read",
    "billing:config:write",
    "payments:read",
    "payments:write",
    "payments:reverse",
    "reconciliation:read",
    "reconciliation:write",
    "credits:read",
    "credits:approve",
    "ledger:read",
    "dues:read",
    "accounting:read",
    "accounting:write",
    "accounting:approve",
    "accounting:reverse",
    "excel:import",
    "excel:export",
    "summaries:read",
    "users:manage",
    "resident:portal",
})

ROLE_PERMISSIONS: Dict[str, FrozenSet[str]] = {
    ROLE_PLATFORM_ADMIN: ALL_PERMISSIONS,
    ROLE_SOCIETY_ADMIN: ALL_PERMISSIONS - {"societies:create"},
    ROLE_COMMITTEE_MEMBER: frozenset({
        "societies:read",
        "society_structure:read",
        "staff:read",
        "vendors:read",
        "flats:read",
        "residents:read",
        "billing:read",
        "billing:config:read",
        "payments:read",
        "reconciliation:read",
        "credits:read",
        "credits:approve",
        "ledger:read",
        "dues:read",
        "accounting:read",
        "summaries:read",
        "excel:export",
    }),
    ROLE_ACCOUNTANT: frozenset({
        "societies:read",
        "society_structure:read",
        "staff:read",
        "vendors:read",
        "flats:read",
        "residents:read",
        "billing:read",
        "billing:config:read",
        "billing:write",
        "payments:read",
        "payments:write",
        "reconciliation:read",
        "reconciliation:write",
        "credits:read",
        "ledger:read",
        "dues:read",
        "accounting:read",
        "excel:import",
        "excel:export",
        "summaries:read",
    }),
    ROLE_STAFF: frozenset(),
    ROLE_RESIDENT: frozenset({
        "resident:portal",
        "billing:read",
        "payments:read",
        "ledger:read",
    }),
}


@dataclass(frozen=True)
class AuthContext:
    user_id: str
    username: str
    role: str
    permissions: FrozenSet[str]
    society_id: Optional[ObjectId] = None
    flat_ids: Tuple[ObjectId, ...] = ()

    @property
    def is_platform_admin(self) -> bool:
        return self.role == ROLE_PLATFORM_ADMIN

    @property
    def is_resident(self) -> bool:
        return self.role == ROLE_RESIDENT

    def has_permission(self, permission: str) -> bool:
        return permission in self.permissions


def permissions_for_role(role: str, custom_permissions: Optional[list[str]] = None) -> FrozenSet[str]:
    base = ROLE_PERMISSIONS.get(role, frozenset())
    if custom_permissions:
        return base | frozenset(custom_permissions)
    return base
