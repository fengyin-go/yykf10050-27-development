"""业务路由汇总：通用资源路由 + 违约金核定流程路由。"""
from __future__ import annotations

from app.routers import penalty, resource

ROUTERS = [resource, penalty]
