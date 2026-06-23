from __future__ import annotations

from typing import Any, Dict, Iterable, List, Tuple

from .models import Endpoint


def filter_endpoints(endpoints: Iterable[Endpoint], context: Dict[str, Any]) -> Tuple[List[Endpoint], List[Endpoint]]:
    items = list(endpoints)
    if not _skip_admin_operations(context):
        return items, []
    included: List[Endpoint] = []
    skipped: List[Endpoint] = []
    for endpoint in items:
        if is_admin_endpoint(endpoint):
            skipped.append(endpoint)
        else:
            included.append(endpoint)
    return included, skipped


def is_admin_endpoint(endpoint: Endpoint) -> bool:
    return endpoint.risk == "admin" or "/admin/" in endpoint.path


def _skip_admin_operations(context: Dict[str, Any]) -> bool:
    return bool(context.get("safety", {}).get("skip_admin_operations", True))
