"""违约金起算审批领域服务。

同一责任主体同一时间只允许一份仍有效的起算审批：更正审批获批后，
原有有效审批自动失效；待批中的更正申请会阻塞同主体的签核，但不阻塞估算。
"""
from __future__ import annotations

from app.services.base import BaseModuleService
from app.store import store


class PenaltyApprovalService(BaseModuleService):
    MODULE = "penalty_approval"
    ENTITY = "起算审批"
    OPERATION_TERM = "起算审批"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "审批编号", "条款编号", "责任主体", "起算依据", "原文位置",
        "计费天数", "未批准起算日", "申请类型", "负责人", "附注",
    ]
    REQUIRED_FIELDS = ["审批编号", "条款编号", "责任主体", "计费天数", "起算依据"]
    STATUS_ORDER = ["待批", "已批准", "已驳回", "已失效"]
    ACTION_RULES = {
        "送审批": "待批",
        "批准审批": "已批准",
        "驳回审批": "已驳回",
        "失效审批": "已失效",
    }
    NEGATIVE_ACTIONS = ["驳回审批", "失效审批"]

    def _create_entry(self, values):
        clause_code = str(values.get("条款编号") or "").strip()
        subject = str(values.get("责任主体") or "").strip()
        if not any(
            row.get("条款编号") == clause_code and row.get("责任主体") == subject
            for row in store.rows("penalty_clause")
        ):
            return None, [f"条款 {clause_code} / 责任主体 {subject} 不存在，不能送审起算审批"]
        if any(
            row.get("条款编号") == clause_code
            and row.get("责任主体") == subject
            and row.get("status") == "待批"
            for row in store.rows(self.MODULE)
        ):
            return None, ["该责任主体已有一份待批审批，须先获批或驳回后才能再次送审"]
        return super()._create_entry(values)

    def _run_action(self, entry_id: int, action: str):
        # 批准更正审批时，把同一责任主体此前仍有效的审批置为失效，
        # 保证同一条款下每个责任主体最多只有一份有效依据。
        result, message = super()._run_action(entry_id, action)
        if result is not None and action == "批准审批":
            for row in store.rows(self.MODULE):
                same_scope = (
                    row["id"] != entry_id
                    and row.get("条款编号") == result.get("条款编号")
                    and row.get("责任主体") == result.get("责任主体")
                    and row.get("status") == "已批准"
                )
                if same_scope:
                    row["status"] = "已失效"
                    row["pending"] = False
                    row["abnormal"] = True
        return result, message
