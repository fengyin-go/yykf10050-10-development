"""业务路由汇总：外部复核专用路由优先注册，其余模块共用通用资源路由。"""
from __future__ import annotations

from app.routers import external_review, resource

# external_review 含与通用 /api/{module} 同前缀的固定路径，先注册以优先匹配。
ROUTERS = [external_review, resource]
