"""Production Environment Gate & Role-Based API-Key Guard for FastAPI v2.

Controls:
  - SCC_ENV=staging|production (default: staging)
      When set to 'production', /api/v1/pipeline/simulate returns 403 Forbidden
      and the UI hides the 'Ingest Test Batch' button.
  - SCC_AUTH_REQUIRED=true|false (default: false)
      When enabled, all mutating endpoints enforce X-SCC-API-Key authentication
      with constant-time comparison and role authorization:
        * NOC_OPERATOR      -> incident review/lifecycle, shadow scan
        * CAMPAIGN_MANAGER  -> campaigns CRUD, targets assign/reconcile
        * ML_ADMIN          -> baseline Promote / Rollback governance
        * ADMIN             -> all roles
"""
from __future__ import annotations

import hmac
import json
import os
from typing import Callable

from fastapi import Header, HTTPException

VALID_ROLES = frozenset({"NOC_OPERATOR", "CAMPAIGN_MANAGER", "ML_ADMIN", "ADMIN"})


def get_scc_env() -> str:
    val = os.getenv("SCC_ENV", "staging").strip().lower()
    return "production" if val in {"prod", "production"} else "staging"


def is_simulation_enabled() -> bool:
    return get_scc_env() != "production"


def is_auth_required() -> bool:
    return os.getenv("SCC_AUTH_REQUIRED", "false").strip().lower() in {"1", "true", "yes"}


def _configured_role_keys() -> dict[str, str]:
    """Return mapping of ROLE -> expected API key from environment."""
    keys: dict[str, str] = {}
    raw_json = os.getenv("SCC_API_KEYS_JSON", "").strip()
    if raw_json:
        try:
            parsed = json.loads(raw_json)
            if isinstance(parsed, dict):
                for k, v in parsed.items():
                    role = str(k).strip().upper()
                    if role in VALID_ROLES and str(v).strip():
                        keys[role] = str(v).strip()
        except Exception:
            pass
    env_map = {
        "ADMIN": "SCC_API_KEY_ADMIN",
        "NOC_OPERATOR": "SCC_API_KEY_NOC",
        "CAMPAIGN_MANAGER": "SCC_API_KEY_CAMPAIGN",
        "ML_ADMIN": "SCC_API_KEY_ML_ADMIN",
    }
    for role, var_name in env_map.items():
        val = os.getenv(var_name, "").strip()
        if val:
            keys[role] = val
    return keys


def _resolve_caller_role(api_key: str | None, requested_role: str | None) -> str | None:
    if not api_key:
        return None
    role_keys = _configured_role_keys()
    if not role_keys:
        return None
    # Match against each configured key using constant-time comparison
    matched_roles = [
        role for role, expected in role_keys.items()
        if hmac.compare_digest(api_key.strip(), expected)
    ]
    if not matched_roles:
        return None
    if "ADMIN" in matched_roles:
        if requested_role and requested_role.strip().upper() in VALID_ROLES:
            return requested_role.strip().upper()
        return "ADMIN"
    if requested_role and requested_role.strip().upper() in matched_roles:
        return requested_role.strip().upper()
    return matched_roles[0]


def require_role(*allowed_roles: str) -> Callable:
    """FastAPI dependency enforcing API-key + role RBAC when SCC_AUTH_REQUIRED=true."""
    allowed = {r.upper() for r in allowed_roles} | {"ADMIN"}

    def _guard(
        x_scc_api_key: str | None = Header(default=None, alias="X-SCC-API-Key"),
        x_scc_role: str | None = Header(default=None, alias="X-SCC-Role"),
    ) -> dict[str, str]:
        if not is_auth_required():
            return {"role": (x_scc_role or "DEV_BYPASS").upper(), "auth": "disabled"}

        role = _resolve_caller_role(x_scc_api_key, x_scc_role)
        if role is None:
            raise HTTPException(
                status_code=401,
                detail="Authentication required: provide a valid X-SCC-API-Key header.",
            )
        if role not in allowed:
            raise HTTPException(
                status_code=403,
                detail=f"Role '{role}' is not authorized for this action (requires one of: {', '.join(sorted(allowed))}).",
            )
        return {"role": role, "auth": "verified"}

    return _guard
