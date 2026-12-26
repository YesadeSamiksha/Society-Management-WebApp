from datetime import datetime, timezone
from typing import Any, Dict, Optional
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
) -> None:
    """Write strictly allowlisted, non-PII operational metadata to audit_logs."""
    safe_meta = {}
    if metadata:
        for k, v in metadata.items():
            if k in _ALLOWED_METADATA_KEYS:
                safe_meta[k] = str(v) if isinstance(v, ObjectId) else v

    doc = {
        "actor": actor,
        "action": action,
        "entity_type": entity_type,
        "entity_id": entity_id,
        "metadata": safe_meta,
        "created_at": datetime.now(timezone.utc),
    }
    await db.audit_logs.insert_one(doc, session=session)
