"""违约金条款领域服务：登记条款原文、人工认定事项与计费参数。

人工认定覆盖起算日缺失、原文中断、计费解释疑义三类情形，
日费与封顶金额同时约束后续估算口径与核定口径。
"""
from __future__ import annotations

from app.services.base import BaseModuleService
from app.store import store


class PenaltyClauseService(BaseModuleService):
    MODULE = "penalty_clause"
    ENTITY = "违约金条款"
    OPERATION_TERM = "条款确认"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "条款编号", "责任主体", "条款原文", "原文位置", "日费", "封顶金额",
        "人工认定事项", "负责人", "附注",
    ]
    REQUIRED_FIELDS = ["条款编号", "责任主体", "日费", "封顶金额"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"条款确认": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def _create_entry(self, values):
        clause_code = str(values.get("条款编号") or "").strip()
        subject = str(values.get("责任主体") or "").strip()
        if any(
            row.get("条款编号") == clause_code and row.get("责任主体") == subject
            for row in store.rows(self.MODULE)
        ):
            return None, [f"条款 {clause_code} 对责任主体 {subject} 已存在，同一条款按责任主体独立登记"]
        return super()._create_entry(values)
