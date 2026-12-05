"""待解释金额结论领域服务。

每份结论按「同一条款 + 责任主体」独立存在，解释按版本累积：
估算版可引用未批准起算日并保留疑义，核定版只能引用已批准审批；
已签核结论允许追加补件解释生成新版本，但不会改写旧签核。
"""
from __future__ import annotations

from app.services.base import BaseModuleService

# 需要跨模块联动的动作只能走违约金流程接口，不能用通用资源路由直接改状态。
FLOW_ONLY_ACTIONS = ("金额估算", "保留解释", "签核确认", "暂缓签核", "恢复待签", "核对预计金额")


class PenaltyAmountService(BaseModuleService):
    MODULE = "penalty_amount"
    ENTITY = "待解释金额结论"
    OPERATION_TERM = "金额解释"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "结论编号", "条款编号", "责任主体", "当前状态", "日费", "封顶金额",
        "采用天数", "估算金额", "核定金额", "当前版本", "阻塞申请", "附注",
    ]
    REQUIRED_FIELDS = ["结论编号", "条款编号", "责任主体", "日费", "封顶金额"]
    STATUS_ORDER = ["待解释", "待签核", "已签核", "暂缓"]
    ACTION_RULES = {}
    NEGATIVE_ACTIONS: list[str] = []

    def create_entry(self, values):
        # 金额结论必须经 penalty_flow 创建，以便同时写入复核待办与 review 镜像。
        return None, ["待解释金额结论需经「违约金核定」流程生成，通用登记入口不开放"]

    def _run_action(self, entry_id: int, action: str):
        if action in FLOW_ONLY_ACTIONS:
            return None, f"动作「{action}」需在违约金核定流程中执行，通用接口不允许直接改状态"
        return super()._run_action(entry_id, action)
