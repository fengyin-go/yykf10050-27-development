"""违约金人工复核待办领域服务。

复核员读取待解释金额结论，核对责任主体、起算依据和封顶金额，
完成签核或保留可继续签核的待办；待办与同主体审批一一对应，
一个责任主体的审批及签核不能替另一责任主体结算。
"""
from __future__ import annotations

from app.services.base import BaseModuleService
from app.services.penalty_amount import FLOW_ONLY_ACTIONS


class PenaltySettlementService(BaseModuleService):
    MODULE = "penalty_settlement"
    ENTITY = "复核待办"
    OPERATION_TERM = "复核签核"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "待办编号", "结论编号", "条款编号", "责任主体", "待办状态", "预计金额",
        "已核对预计金额", "签核金额", "采用审批", "阻塞申请", "负责人", "附注",
    ]
    REQUIRED_FIELDS = ["待办编号", "结论编号", "条款编号", "责任主体"]
    STATUS_ORDER = ["待解释", "待签核", "已签核", "暂缓"]
    ACTION_RULES = {}
    NEGATIVE_ACTIONS: list[str] = []

    def create_entry(self, values):
        # 复核待办由金额结论自动写入，不允许脱离结论单独登记。
        return None, ["复核待办由待解释金额结论自动写入，通用登记入口不开放"]

    def _run_action(self, entry_id: int, action: str):
        if action in FLOW_ONLY_ACTIONS:
            return None, f"动作「{action}」需在违约金核定流程中执行，通用接口不允许直接改状态"
        return super()._run_action(entry_id, action)
