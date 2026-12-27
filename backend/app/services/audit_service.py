from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from bson import ObjectId
from pymongo.asynchronous.client_session import AsyncClientSession
from pymongo.asynchronous.database import AsyncDatabase

_ALLOWED_METADATA_KEYS = frozenset({
    "flat_id",
    "bill_id",
    "payment_id",
    "reverses_payment_id",
    "receipt_number",
    "bill_number",
    "amount",
    "allocation_mode",
    "policy_version",
    "eligible_overdue_days",
    "rounding_residual",
    "reason",
    "decision",
    "balance_reconciled",
    "status",
    "batch_id",
    "valid_rows",
    "credit_tx_id",
    "reverses_transaction_id",
})


async def write_audit_log(
    db: AsyncDatabase,
    action: str,
    entity_type: str,
    entity_id: Optional[ObjectId] = None,
    metadata: Optional[Dict[str, Any]] = None,
    actor: str = "admin",
    session: Optional[AsyncClientSession] = None,
    society_id: Optional[ObjectId] = None,
    scope: Optional[str] = None,
) -> None:
    """Write strictly allowlisted, non-PII operational metadata to append-only audit_logs."""
    safe_meta = {}
    if metadata:
        for k, v in metadata.items():
            if k in _ALLOWED_METADATA_KEYS:
                safe_meta[k] = str(v) if isinstance(v, ObjectId) else v

    resolved_scope = scope or ("society" if society_id is not None else "platform")
    doc: Dict[str, Any] = {
        "actor": actor,
        "scope": resolved_scope,
        "action": action,
        "entity_type": entity_type,
        "entity_id": entity_id,
        "metadata": safe_meta,
        "created_at": datetime.now(timezone.utc),
    }
    if society_id is not None:
        doc["society_id"] = society_id
    await db.audit_logs.insert_one(doc, session=session)


async def list_audit_logs(
    db: AsyncDatabase,
    *,
    society_id: Optional[ObjectId] = None,
    is_platform_admin: bool = False,
    limit: int = 200,
) -> List[Dict[str, Any]]:
    """Retrieve audit logs strictly scoped to the caller's society (unless platform admin)."""
    if is_platform_admin:
        query: Dict[str, Any] = {"society_id": society_id} if society_id is not None else {}
    else:
        if society_id is None:
            raise PermissionError("Society context required to query audit logs.")
        query = {"society_id": society_id}

    docs = await db.audit_logs.find(query).sort("created_at", -1).to_list(length=limit)
    return [
        {
            "id": str(d["_id"]),
            "society_id": str(d["society_id"]) if d.get("society_id") else None,
            "scope": d.get("scope", "society" if d.get("society_id") else "platform"),
            "actor": d.get("actor", ""),
            "action": d.get("action", ""),
            "entity_type": d.get("entity_type", ""),
            "entity_id": str(d["entity_id"]) if d.get("entity_id") else None,
            "metadata": d.get("metadata", {}),
            "created_at": d.get("created_at"),
        }
        for d in docs
    ]
