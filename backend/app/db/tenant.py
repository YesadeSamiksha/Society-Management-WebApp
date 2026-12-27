from typing import Any, Dict, Optional
from bson import ObjectId


def tenant_query(society_id: Optional[ObjectId], extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Build a MongoDB filter dict scoped to society_id when provided."""
    query: Dict[str, Any] = dict(extra) if extra else {}
    if society_id is not None:
        query["society_id"] = society_id
    return query


def tenant_counter_id(society_id: Optional[ObjectId], base_counter_id: str) -> str:
    """Scope sequence counter IDs by society_id to prevent cross-tenant number collisions."""
    if society_id is not None:
        return f"{str(society_id)}:{base_counter_id}"
    return base_counter_id


def tenant_storage_key(society_id: Optional[ObjectId], key: str) -> str:
    """Prefix S3/local storage object keys with society_id when available."""
    clean = key.lstrip("/")
    if society_id is None:
        return clean
    prefix = f"{str(society_id)}/"
    if clean.startswith(prefix):
        return clean
    return f"{prefix}{clean}"
