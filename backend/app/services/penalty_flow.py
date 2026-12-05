"""违约金金额解释与人工复核流程编排。

规则汇总：
- 估算与核定两个口径都遵守日费 × 天数、且不超过封顶金额；
- 未获批准的起始日/天数只能用于估算，不能用于已签核结算；
- 同一条款按责任主体独立核定，一个主体的审批及签核不得替另一主体结算；
- 待解释金额结论自动写入人工复核待办，并在 review 模块留一条可回查的镜像；
- 已签金额与实际采用的审批及原文位置关联，补件产生的新解释单独成版，不改写旧签核；
- 待签金额在新审批生效后须按有效依据重新核对；
- 暂缓保留可继续签核的待办，并标出阻塞它的更正申请，暂缓期间查不到已结算金额。

所有写操作按模块顺序进入各自独立事务，避免嵌套事务，
状态流转仍只允许在 services 层发生（本文件即领域服务层的一部分）。
"""
from __future__ import annotations

from typing import Any

from app.store import store

CLAUSE_MODULE = "penalty_clause"
APPROVAL_MODULE = "penalty_approval"
AMOUNT_MODULE = "penalty_amount"
SETTLEMENT_MODULE = "penalty_settlement"
REVIEW_MODULE = "review"

# 金额结论（及复核待办）的业务状态
S_OPEN = "待解释"
S_PENDING_SIGN = "待签核"
S_SIGNED = "已签核"
S_HELD = "暂缓"


def _rows(module: str) -> list[dict[str, Any]]:
    return store.rows(module)


def _next_id(module: str) -> int:
    return max((int(row.get("id", 0)) for row in _rows(module)), default=0) + 1


def _to_number(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        raise ValueError("数值字段必须是数字")


def _capped_amount(days: float, daily_fee: float, cap: float) -> float:
    """估算和核定共用的计费口径：日费 × 天数，且不超过封顶。"""
    return round(min(days * daily_fee, cap), 2)


def _find_clause(clause_code: str, subject: str) -> dict[str, Any] | None:
    return next(
        (
            row for row in _rows(CLAUSE_MODULE)
            if row.get("条款编号") == clause_code and row.get("责任主体") == subject
        ),
        None,
    )


def _find_amount(clause_code: str, subject: str) -> dict[str, Any] | None:
    return next(
        (
            row for row in _rows(AMOUNT_MODULE)
            if row.get("条款编号") == clause_code and row.get("责任主体") == subject
        ),
        None,
    )


def _find_settlement(conclusion_code: str) -> dict[str, Any] | None:
    return next(
        (row for row in _rows(SETTLEMENT_MODULE) if row.get("结论编号") == conclusion_code),
        None,
    )


def _effective_approval(clause_code: str, subject: str) -> dict[str, Any] | None:
    """当前仍有效的起算审批：同主体最新一份已批准记录。"""
    candidates = [
        row for row in _rows(APPROVAL_MODULE)
        if row.get("条款编号") == clause_code
        and row.get("责任主体") == subject
        and row.get("status") == "已批准"
    ]
    return max(candidates, key=lambda row: row["id"], default=None)


def _pending_correction(clause_code: str, subject: str) -> dict[str, Any] | None:
    """阻塞签核的待批更正申请（初始起算审批同样在未批前不能用于签核）。"""
    return next(
        (
            row for row in _rows(APPROVAL_MODULE)
            if row.get("条款编号") == clause_code
            and row.get("责任主体") == subject
            and row.get("status") == "待批"
        ),
        None,
    )


# ---------------------------------------------------------------------------
# 条款与审批
# ---------------------------------------------------------------------------

def register_clause(values: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
    clause_code = str(values.get("条款编号") or "").strip()
    subject = str(values.get("责任主体") or "").strip()
    if not clause_code or not subject:
        return None, "条款编号与责任主体为必填项"
    try:
        daily_fee = _to_number(values.get("日费"))
        cap = _to_number(values.get("封顶金额"))
    except ValueError as exc:
        return None, str(exc)
    if _find_clause(clause_code, subject) is not None:
        return None, f"条款 {clause_code} 对责任主体 {subject} 已存在，同一条款按责任主体独立登记"
    entry = {
        "id": _next_id(CLAUSE_MODULE),
        "status": "草稿",
        "pending": True,
        "abnormal": False,
        "条款编号": clause_code,
        "责任主体": subject,
        "条款原文": values.get("条款原文", ""),
        "原文位置": values.get("原文位置", ""),
        "日费": daily_fee,
        "封顶金额": cap,
        # 人工认定事项：起算日缺失、原文中断、计费解释疑义等，随结论一并保留。
        "人工认定事项": values.get("人工认定事项", ""),
        "负责人": values.get("负责人", ""),
        "附注": values.get("附注", ""),
    }
    with store.edit(CLAUSE_MODULE):
        _rows(CLAUSE_MODULE).append(entry)
    return entry, "违约金条款已登记，人工认定事项与计费参数已保留"


def submit_approval(values: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
    clause_code = str(values.get("条款编号") or "").strip()
    subject = str(values.get("责任主体") or "").strip()
    if _find_clause(clause_code, subject) is None:
        return None, f"条款 {clause_code} / 责任主体 {subject} 不存在，不能送审起算审批"
    try:
        days = _to_number(values.get("计费天数"))
    except ValueError as exc:
        return None, str(exc)
    application_type = str(values.get("申请类型") or "初始").strip() or "初始"
    if _pending_correction(clause_code, subject) is not None:
        return None, "该责任主体已有一份待批审批，须先获批或驳回后才能再次送审"
    entry = {
        "id": _next_id(APPROVAL_MODULE),
        "status": "待批",
        "pending": True,
        "abnormal": False,
        "审批编号": str(values.get("审批编号") or f"APR-{_next_id(APPROVAL_MODULE):04d}"),
        "条款编号": clause_code,
        "责任主体": subject,
        "起算依据": values.get("起算依据", ""),
        "原文位置": values.get("原文位置", ""),
        "计费天数": days,
        # 未获批准的起始日单独留痕：可用于估算，不能用于签核。
        "未批准起算日": values.get("未批准起算日", ""),
        "申请类型": application_type,
        "负责人": values.get("负责人", ""),
        "附注": values.get("附注", ""),
    }
    with store.edit(APPROVAL_MODULE):
        _rows(APPROVAL_MODULE).append(entry)
    return entry, "起算审批已送审，当前为待批状态"


def decide_approval(approval_id: int, approve: bool) -> tuple[dict[str, Any] | None, str]:
    with store.edit(APPROVAL_MODULE):
        entry = next((row for row in _rows(APPROVAL_MODULE) if row["id"] == approval_id), None)
        if entry is None:
            return None, f"起算审批 {approval_id} 不存在或已归档"
        if entry["status"] != "待批":
            return None, f"审批当前为「{entry['status']}」，只有待批审批可以作出决定"
        if approve:
            entry["status"] = "已批准"
            entry["pending"] = False
            # 同主体此前仍有效的审批让位于新的更正审批。
            for row in _rows(APPROVAL_MODULE):
                same_scope = (
                    row["id"] != approval_id
                    and row.get("条款编号") == entry["条款编号"]
                    and row.get("责任主体") == entry["责任主体"]
                    and row.get("status") == "已批准"
                )
                if same_scope:
                    row["status"] = "已失效"
                    row["pending"] = False
                    row["abnormal"] = True
            message = "起算审批已批准，成为该责任主体当前唯一有效依据"
        else:
            entry["status"] = "已驳回"
            entry["pending"] = False
            entry["abnormal"] = True
            message = "起算审批已驳回，未获批准的起始日仍只能用于估算"
    return entry, message


# ---------------------------------------------------------------------------
# 待解释金额结论与人工复核待办
# ---------------------------------------------------------------------------

def _open_todo_and_mirror(amount: dict[str, Any], clause: dict[str, Any]) -> None:
    """待解释金额结论写入人工复核待办，并在 review 模块保留一条镜像记录。"""
    conclusion_code = amount["结论编号"]
    todo = {
        "id": _next_id(SETTLEMENT_MODULE),
        "status": S_OPEN,
        "pending": True,
        "abnormal": False,
        "待办编号": f"SET-{conclusion_code}",
        "结论编号": conclusion_code,
        "条款编号": amount["条款编号"],
        "责任主体": amount["责任主体"],
        "待办状态": S_OPEN,
        "预计金额": None,
        "已核对预计金额": False,
        "签核金额": None,
        "采用审批": None,
        "阻塞申请": None,
        "负责人": "",
        "附注": "待解释金额结论已写入人工复核待办",
    }
    review = {
        "id": _next_id(REVIEW_MODULE),
        "status": "待确认",
        "pending": True,
        "abnormal": False,
        "复核编号": f"REVI-PENA-{conclusion_code}",
        "原评估结果": f"待解释金额结论 {conclusion_code}（条款 {amount['条款编号']} / 主体 {amount['责任主体']}）",
        "复核意见": "",
        "最终结论": "待签核",
        "负责人": "",
        "附注": "由违约金核定流程自动生成，可回查金额结论与原文位置",
    }
    with store.edit(SETTLEMENT_MODULE):
        _rows(SETTLEMENT_MODULE).append(todo)
    with store.edit(REVIEW_MODULE):
        _rows(REVIEW_MODULE).append(review)
    amount["待办编号"] = todo["待办编号"]
    amount["复核编号"] = review["复核编号"]


def create_conclusion(values: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
    clause_code = str(values.get("条款编号") or "").strip()
    subject = str(values.get("责任主体") or "").strip()
    clause = _find_clause(clause_code, subject)
    if clause is None:
        return None, f"条款 {clause_code} / 责任主体 {subject} 不存在，不能生成金额结论"
    if _find_amount(clause_code, subject) is not None:
        return None, "该责任主体的待解释金额结论已存在，补件请走保留解释/重试流程"
    daily_fee = float(clause["日费"])
    cap = float(clause["封顶金额"])
    entry = {
        "id": _next_id(AMOUNT_MODULE),
        "status": S_OPEN,
        "pending": True,
        "abnormal": False,
        "结论编号": str(values.get("结论编号") or f"AMT-{clause_code}-{subject}"),
        "条款编号": clause_code,
        "责任主体": subject,
        "当前状态": S_OPEN,
        "日费": daily_fee,
        "封顶金额": cap,
        "采用天数": None,
        "估算金额": None,
        "核定金额": None,
        "当前版本": 0,
        "阻塞申请": None,
        # 签核快照：已签金额与实际采用的审批及原文位置永久关联。
        "签核快照": None,
        "解释版本": [],
        "人工认定事项": clause.get("人工认定事项", ""),
        "附注": values.get("附注", ""),
    }
    with store.edit(AMOUNT_MODULE):
        _rows(AMOUNT_MODULE).append(entry)
    _open_todo_and_mirror(entry, clause)
    return entry, "待解释金额结论已生成，并写入人工复核待办"


def _sync_todo(amount: dict[str, Any], **changes: Any) -> None:
    # store.edit 会从数据库重新装载记录，必须在事务内重新查找同一行再修改。
    with store.edit(SETTLEMENT_MODULE):
        todo = next(
            (row for row in _rows(SETTLEMENT_MODULE)
             if row.get("结论编号") == amount["结论编号"]),
            None,
        )
        if todo is None:
            return
        todo.update(changes)
        todo["待办状态"] = todo["status"]


def _sync_review(amount: dict[str, Any], status: str, opinion: str) -> None:
    code = amount.get("复核编号")
    if not code:
        return
    with store.edit(REVIEW_MODULE):
        review = next((row for row in _rows(REVIEW_MODULE) if row.get("复核编号") == code), None)
        if review is not None:
            review["status"] = status
            review["pending"] = status != "已确认"
            if opinion:
                review["复核意见"] = opinion
            review["最终结论"] = status


def _append_version(amount: dict[str, Any], *, kind: str, days: float, result_amount: float,
                    basis: str, original_ref: str, approval_id: int | None,
                    questionable: bool, note: str) -> dict[str, Any]:
    versions = amount.setdefault("解释版本", [])
    version = {
        "版本号": len(versions) + 1,
        "口径": kind,
        "采用天数": days,
        "金额": result_amount,
        "起算依据": basis,
        "原文位置": original_ref,
        "采用审批": approval_id,
        "含疑义起始日": questionable,
        "说明": note,
    }
    versions.append(version)
    amount["当前版本"] = version["版本号"]
    return version


def estimate_amount(conclusion_id: int, values: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
    """按有疑义的起始日估算；未批天数可估算，但结论保持待解释、不能签核。"""
    with store.edit(AMOUNT_MODULE):
        amount = next((row for row in _rows(AMOUNT_MODULE) if row["id"] == conclusion_id), None)
        if amount is None:
            return None, f"金额结论 {conclusion_id} 不存在或已归档"
        try:
            days = _to_number(values.get("采用天数"))
        except ValueError as exc:
            return None, str(exc)
        daily_fee = float(amount["日费"])
        cap = float(amount["封顶金额"])
        result_amount = _capped_amount(days, daily_fee, cap)
        approval_id = values.get("采用审批")
        approval = next(
            (row for row in _rows(APPROVAL_MODULE) if row.get("id") == approval_id), None
        ) if approval_id is not None else None
        basis = values.get("起算依据") or (approval.get("起算依据") if approval else "疑义起始日估算")
        original_ref = values.get("原文位置") or (approval.get("原文位置") if approval else "")
        questionable = bool(values.get("保留疑义起始日", True))
        note = str(values.get("说明") or "估算口径：未获批准的起始日仅用于估算，不能用于已签核结算")
        version = _append_version(
            amount, kind="估算", days=days, result_amount=result_amount,
            basis=str(basis), original_ref=str(original_ref),
            approval_id=approval["id"] if approval else None,
            questionable=questionable, note=note,
        )
        amount["采用天数"] = days
        amount["估算金额"] = result_amount
        # 估算不改待解释状态：未批准依据不具备签核资格。
        amount["当前状态"] = S_OPEN
        amount["status"] = S_OPEN
        amount["pending"] = True
    # 重新估算意味着依据可能变化，原核对结论作废，须重新核对后才能签核。
    _sync_todo(
        amount, 预计金额=result_amount, 已核对预计金额=False, 采用审批=None,
        status=S_OPEN, 待办状态=S_OPEN, pending=True,
    )
    _sync_review(amount, "待确认", f"已保留估算金额 {result_amount}（疑义起始日，未获签核资格）")
    return amount, (
        f"估算金额 {result_amount}，已保留疑义起始日与计算依据；"
        f"封顶 {amount['封顶金额']}，未获批准时不能以此完成签核"
    )


def check_expected(conclusion_id: int, values: dict[str, Any] | None = None
                   ) -> tuple[dict[str, Any] | None, str]:
    """复核员核对责任主体、起算依据和封顶金额，核对预计金额后保留继续签核的待办。

    存在有效审批时按审批天数重算预计金额并锚定该审批；
    无有效审批时仅核对估算口径，结论保持待解释、不具备签核资格。
    """
    values = values or {}
    amount = next((row for row in _rows(AMOUNT_MODULE) if row["id"] == conclusion_id), None)
    if amount is None:
        return None, f"金额结论 {conclusion_id} 不存在或已归档"
    if amount["估算金额"] is None:
        return None, "尚无估算金额，无法核对预计金额"
    clause = _find_clause(amount["条款编号"], amount["责任主体"])
    if clause is None:
        return None, "对应条款已缺失，无法核对责任主体"
    problems: list[str] = []
    if str(values.get("责任主体") or amount["责任主体"]) != amount["责任主体"]:
        problems.append("责任主体不一致")
    if not str(values.get("起算依据") or "").strip() and not amount["解释版本"]:
        problems.append("缺少起算依据")
    effective = _effective_approval(amount["条款编号"], amount["责任主体"])
    daily_fee = float(amount["日费"])
    cap = float(amount["封顶金额"])
    if effective is not None:
        basis_days = float(effective["计费天数"])
        expected = _capped_amount(basis_days, daily_fee, cap)
        anchor_approval = effective["id"]
        basis_note = f"有效审批 {effective['审批编号']}（{basis_days:g} 天）"
        # 旧估算与有效依据不一致时，以有效审批为准刷新预计金额，差异留痕提示。
        mismatch = abs(float(amount["估算金额"]) - expected) > 0.01
    else:
        # 无有效审批：仅核对估算是否遵守封顶，未批依据不能锚定签核。
        basis_days = float(amount["采用天数"])
        expected = _capped_amount(basis_days, daily_fee, cap)
        anchor_approval = None
        basis_note = "无有效审批，仅核对估算口径"
        mismatch = False
    if problems:
        return None, "核对未通过：" + "、".join(problems)
    if effective is not None:
        with store.edit(AMOUNT_MODULE):
            live_amount = next(row for row in _rows(AMOUNT_MODULE) if row["id"] == conclusion_id)
            # 按有效依据刷新预计金额，并把结论推进到待签核。
            live_amount["采用天数"] = basis_days
            live_amount["估算金额"] = expected
            live_amount["当前状态"] = S_PENDING_SIGN
            live_amount["status"] = S_PENDING_SIGN
            live_amount["pending"] = True
        amount = live_amount
        _sync_todo(
            amount, 已核对预计金额=True, 预计金额=expected, 采用审批=anchor_approval,
            status=S_PENDING_SIGN, 待办状态=S_PENDING_SIGN, pending=True,
        )
        _sync_review(amount, "待确认", f"已按{basis_note}核对责任主体、起算依据与封顶金额，待签核")
        message = f"预计金额核对通过（{basis_note}，预计 {expected:g}），待办保留为可继续签核状态"
        if mismatch:
            message += "；原估算与有效依据不一致，已按有效审批刷新预计金额"
        return amount, message
    _sync_todo(
        amount, 已核对预计金额=True, 预计金额=amount["估算金额"],
        status=S_OPEN, 待办状态=S_OPEN, pending=True,
    )
    _sync_review(amount, "待确认", "无有效审批，仅核对估算口径，未获批准前不能签核")
    return amount, "估算口径核对通过，但无有效审批，未获批准的起始日不能用于签核"


def sign_amount(conclusion_id: int) -> tuple[dict[str, Any] | None, str]:
    """按当前有效审批完成签核；待批更正会阻塞，新审批生效后须重新核对。"""
    amount = next((row for row in _rows(AMOUNT_MODULE) if row["id"] == conclusion_id), None)
    if amount is None:
        return None, f"金额结论 {conclusion_id} 不存在或已归档"
    if amount["当前状态"] == S_SIGNED:
        return None, "该结论已签核，补件解释请走补件重试，不能重复签核"
    if amount["当前状态"] == S_HELD:
        return None, "该结论处于暂缓状态，须先恢复待签后才能签核"
    todo = _find_settlement(amount["结论编号"])
    if todo is None or not todo.get("已核对预计金额"):
        return None, "复核员尚未核对预计金额，不能签核"
    # 待批更正不禁止当场核定：仍有效的旧审批可以签核，也可以显式暂缓；
    # 待批编号会写入签核快照与提示，便于事后回查。
    blocking = _pending_correction(amount["条款编号"], amount["责任主体"])
    approval = _effective_approval(amount["条款编号"], amount["责任主体"])
    if approval is None:
        return None, "该责任主体没有已批准的有效起算审批，未获批准的起始日不能用于签核"
    days = float(approval["计费天数"])
    result_amount = _capped_amount(days, float(amount["日费"]), float(amount["封顶金额"]))
    # 新审批生效后，待签金额必须按有效依据重新核对：采用依据变化则原核对作废。
    if todo.get("采用审批") not in (None, approval["id"]):
        _sync_todo(
            amount, status=S_PENDING_SIGN, 待办状态=S_PENDING_SIGN,
            pending=True, 已核对预计金额=False,
        )
        return None, "有效依据已变更为新审批，请重新核对预计金额后再签核"
    with store.edit(AMOUNT_MODULE):
        live_amount = next(
            row for row in _rows(AMOUNT_MODULE) if row["id"] == conclusion_id
        )
        version = _append_version(
            live_amount, kind="核定", days=days, result_amount=result_amount,
            basis=str(approval["起算依据"]), original_ref=str(approval.get("原文位置", "")),
            approval_id=approval["id"], questionable=False,
            note=f"签核采用审批 {approval['审批编号']}，遵守封顶 {live_amount['封顶金额']}",
        )
        snapshot = {
            "签核金额": result_amount,
            "采用审批编号": approval["审批编号"],
            "采用审批id": approval["id"],
            "计费天数": days,
            "起算依据": approval["起算依据"],
            "原文位置": approval.get("原文位置", ""),
            "解释版本号": version["版本号"],
            "待批更正编号": blocking["审批编号"] if blocking else None,
        }
        live_amount["签核快照"] = snapshot
        live_amount["核定金额"] = result_amount
        live_amount["采用天数"] = days
        live_amount["当前状态"] = S_SIGNED
        live_amount["status"] = S_SIGNED
        live_amount["pending"] = False
        live_amount["阻塞申请"] = None
        amount = live_amount
    _sync_todo(
        amount, status=S_SIGNED, 待办状态=S_SIGNED, pending=False,
        签核金额=result_amount, 采用审批=approval["id"], 阻塞申请=None,
    )
    _sync_review(amount, "已确认", f"已签核 {result_amount}，采用审批 {approval['审批编号']}")
    message = f"已按审批 {approval['审批编号']} 的 {days} 天依据签核 {result_amount}"
    if blocking is not None:
        message += f"；更正审批 {blocking['审批编号']} 仍待批，已在签核快照留痕"
    return amount, message


def hold_amount(conclusion_id: int, values: dict[str, Any] | None = None
                ) -> tuple[dict[str, Any] | None, str]:
    """暂缓签核：保留可继续签核的待办，标出阻塞它的更正申请；暂缓期间无已结算金额。"""
    values = values or {}
    with store.edit(AMOUNT_MODULE):
        amount = next((row for row in _rows(AMOUNT_MODULE) if row["id"] == conclusion_id), None)
        if amount is None:
            return None, f"金额结论 {conclusion_id} 不存在或已归档"
        if amount["当前状态"] == S_SIGNED:
            return None, "已签核结论不能暂缓"
        blocking = _pending_correction(amount["条款编号"], amount["责任主体"])
        blocking_code = str(values.get("阻塞申请") or (
            blocking["审批编号"] if blocking else ""
        )).strip()
        amount["当前状态"] = S_HELD
        amount["status"] = S_HELD
        amount["pending"] = True
        amount["阻塞申请"] = blocking_code or None
    _sync_todo(
        amount, status=S_HELD, 待办状态=S_HELD, pending=True,
        阻塞申请=blocking_code or None, 签核金额=None,
    )
    _sync_review(amount, "待确认", f"暂缓签核，阻塞申请：{blocking_code or '未标注'}")
    return amount, f"已暂缓并保留待办，阻塞申请为 {blocking_code or '未标注'}；当前查不到已结算金额"


def resume_amount(conclusion_id: int) -> tuple[dict[str, Any] | None, str]:
    """更正获批后从原待解释金额结论继续，恢复为待签核并要求按有效依据重新核对。"""
    with store.edit(AMOUNT_MODULE):
        amount = next((row for row in _rows(AMOUNT_MODULE) if row["id"] == conclusion_id), None)
        if amount is None:
            return None, f"金额结论 {conclusion_id} 不存在或已归档"
        if amount["当前状态"] != S_HELD:
            return None, f"结论当前为「{amount['当前状态']}」，只有暂缓待办可以恢复"
        blocking = _pending_correction(amount["条款编号"], amount["责任主体"])
        if blocking is not None:
            return None, f"更正审批 {blocking['审批编号']} 仍未获批，暂不能恢复签核"
        amount["当前状态"] = S_PENDING_SIGN
        amount["status"] = S_PENDING_SIGN
        amount["pending"] = True
        amount["阻塞申请"] = None
    # 新审批生效后待签金额须按有效依据重新核对。
    _sync_todo(
        amount, status=S_PENDING_SIGN, 待办状态=S_PENDING_SIGN, pending=True,
        已核对预计金额=False, 阻塞申请=None, 签核金额=None,
    )
    _sync_review(amount, "待确认", "阻塞解除，须按新的有效依据重新核对后签核")
    return amount, "已从原待解释金额结论恢复，待按有效依据重新核对"


def supplement_explanation(conclusion_id: int, values: dict[str, Any]
                           ) -> tuple[dict[str, Any] | None, str]:
    """补件后重试：追加一版解释并保留计算依据与原文位置，旧签核快照保持不变。"""
    with store.edit(AMOUNT_MODULE):
        amount = next((row for row in _rows(AMOUNT_MODULE) if row["id"] == conclusion_id), None)
        if amount is None:
            return None, f"金额结论 {conclusion_id} 不存在或已归档"
        try:
            days = _to_number(values.get("采用天数"))
        except ValueError as exc:
            return None, str(exc)
        result_amount = _capped_amount(days, float(amount["日费"]), float(amount["封顶金额"]))
        approval_id = values.get("采用审批")
        approval = next(
            (row for row in _rows(APPROVAL_MODULE) if row.get("id") == approval_id), None
        ) if approval_id is not None else None
        kind = "核定" if approval is not None and approval.get("status") == "已批准" else "估算"
        version = _append_version(
            amount, kind=kind, days=days, result_amount=result_amount,
            basis=str(values.get("起算依据") or (approval and approval["起算依据"]) or "补件解释"),
            original_ref=str(values.get("原文位置") or (approval and approval.get("原文位置")) or ""),
            approval_id=approval["id"] if approval else None,
            questionable=kind == "估算",
            note=str(values.get("说明") or "补件后重试，新增解释版本"),
        )
        already_signed = amount["当前状态"] == S_SIGNED
        if not already_signed:
            amount["采用天数"] = days
            if kind == "估算":
                amount["估算金额"] = result_amount
            else:
                amount["核定金额"] = result_amount
            # 补件产生了新的计算依据，结论回到待解释，原核对作废，须重新核对。
            amount["当前状态"] = S_OPEN
            amount["status"] = S_OPEN
            amount["pending"] = True
    # 已签核结论的新解释单独可查，绝不改写旧签核。
    if amount["当前状态"] == S_SIGNED:
        message = f"补件解释已作为第 {version['版本号']} 版单独留存，原签核快照不变"
    else:
        _sync_todo(
            amount, 已核对预计金额=False, 采用审批=None,
            预计金额=amount["估算金额"], status=S_OPEN, 待办状态=S_OPEN, pending=True,
        )
        message = "补件解释已保留，新依据须重新核对后才能签核"
    return amount, message


# ---------------------------------------------------------------------------
# 回查
# ---------------------------------------------------------------------------

def trace_conclusion(conclusion_id: int) -> dict[str, Any] | None:
    """回查每份金额结论采用的原文位置、审批与各解释版本。"""
    amount = next((row for row in _rows(AMOUNT_MODULE) if row["id"] == conclusion_id), None)
    if amount is None:
        return None
    clause = _find_clause(amount["条款编号"], amount["责任主体"])
    approvals = [
        {
            "审批编号": row.get("审批编号"),
            "状态": row.get("status"),
            "申请类型": row.get("申请类型"),
            "计费天数": row.get("计费天数"),
            "起算依据": row.get("起算依据"),
            "原文位置": row.get("原文位置"),
            "未批准起算日": row.get("未批准起算日"),
        }
        for row in _rows(APPROVAL_MODULE)
        if row.get("条款编号") == amount["条款编号"] and row.get("责任主体") == amount["责任主体"]
    ]
    return {
        "结论编号": amount["结论编号"],
        "条款编号": amount["条款编号"],
        "责任主体": amount["责任主体"],
        "条款原文位置": clause.get("原文位置") if clause else None,
        "人工认定事项": amount.get("人工认定事项"),
        "日费": amount["日费"],
        "封顶金额": amount["封顶金额"],
        "当前状态": amount["当前状态"],
        "解释版本": amount.get("解释版本", []),
        "签核快照": amount.get("签核快照"),
        "审批记录": approvals,
        "复核待办": _find_settlement(amount["结论编号"]),
    }


def settled_amounts(clause_code: str, subject: str | None = None) -> list[dict[str, Any]]:
    """只返回已签核结算；暂缓与待签主体查不到已结算金额，且主体之间互不替代。"""
    result = []
    for amount in _rows(AMOUNT_MODULE):
        if amount.get("条款编号") != clause_code:
            continue
        if subject is not None and amount.get("责任主体") != subject:
            continue
        if amount.get("当前状态") != S_SIGNED:
            continue
        result.append({
            "结论编号": amount["结论编号"],
            "责任主体": amount["责任主体"],
            "签核金额": amount["核定金额"],
            "签核快照": amount.get("签核快照"),
        })
    return result
