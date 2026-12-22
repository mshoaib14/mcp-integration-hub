"""Shared route types: callers with a given scope, and list limits."""

from typing import Annotated

from fastapi import Depends, Query

from mcp_hub.api.v1.dependencies import require_scope
from mcp_hub.security.authentication.principal import Principal, Scope

Reader = Annotated[Principal, Depends(require_scope(Scope.HUB_READ))]
Manager = Annotated[Principal, Depends(require_scope(Scope.HUB_MANAGE))]
Approver = Annotated[Principal, Depends(require_scope(Scope.APPROVALS_DECIDE))]
Auditor = Annotated[Principal, Depends(require_scope(Scope.AUDIT_READ))]
Limit = Annotated[int, Query(ge=1, le=200)]
