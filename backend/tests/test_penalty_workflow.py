# 违约金核定流程测试：估算/核定双口径、补件重试、人工复核签核与原文回查。
import os
import tempfile

import pytest

from app.services import penalty_flow as flow
from app.store import store


@pytest.fixture()
def fresh_db():
    """每个用例使用独立 SQLite 文件，保证种子数据与写入互不污染。"""
    tmp_dir = tempfile.mkdtemp(prefix="wb-penalty-")
    db_path = os.path.join(tmp_dir, "workbench.sqlite3")
    os.environ["WORKBENCH_DB"] = db_path
    # store 在模块导入时已按旧路径初始化，这里强制按新路径重建。
    store.path = type(store.path)(db_path)
    with store.connect() as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS modules (name TEXT PRIMARY KEY, records TEXT NOT NULL)")
    from app.seed import SEED_ROWS
    import json
    with store.connect() as db, db:
        db.executemany(
            "INSERT OR IGNORE INTO modules VALUES (?,?)",
            [(name, json.dumps(rows, ensure_ascii=False)) for name, rows in SEED_ROWS.items()],
        )
    yield store


def make_clause(store_, code="PENA-T1", subject="甲方", daily=100, cap=600):
    entry, msg = flow.register_clause({
        "条款编号": code,
        "责任主体": subject,
        "条款原文": "逾期交付按每日100元支付违约金，累计不超过600元。",
        "原文位置": f"合同正文第8条（{subject}）",
        "日费": daily,
        "封顶金额": cap,
        "人工认定事项": "起算日缺失；原文中断；计费解释疑义",
    })
    assert entry is not None, msg
    return entry


def amount_row(store_, code, subject):
    return next(
        row for row in store_.rows("penalty_amount")
        if row["条款编号"] == code and row["责任主体"] == subject
    )


def todo_row(store_, code, subject):
    amount = amount_row(store_, code, subject)
    return next(
        row for row in store_.rows("penalty_settlement")
        if row["结论编号"] == amount["结论编号"]
    )


class TestEstimateAndCap:
    def test_questionable_ten_day_estimate_is_capped_and_kept(self, fresh_db):
        # 日费 100、上限 600、按有疑义的十天起算，估算 600 并保留疑义起始日。
        make_clause(fresh_db)
        conclusion, msg = flow.create_conclusion({"条款编号": "PENA-T1", "责任主体": "甲方"})
        assert conclusion is not None, msg

        amount, msg = flow.estimate_amount(conclusion["id"], {
            "采用天数": 10,
            "起算依据": "有疑义的起始日（补件前暂估）",
            "原文位置": "合同正文第8条第2款",
            "保留疑义起始日": True,
        })
        assert amount["估算金额"] == 600  # 100 × 10 = 1000，封顶 600
        assert amount["当前状态"] == "待解释"
        assert amount["解释版本"][0]["含疑义起始日"] is True
        assert amount["解释版本"][0]["原文位置"] == "合同正文第8条第2款"

        # 未获批准时不能以估算完成签核。
        result, _ = flow.sign_amount(conclusion["id"])
        assert result is None

        # 待解释金额结论已写入人工复核待办，并在 review 模块有镜像。
        todo = todo_row(fresh_db, "PENA-T1", "甲方")
        assert todo["待办状态"] == "待解释"
        assert todo["预计金额"] == 600
        mirror = next(
            row for row in fresh_db.rows("review")
            if row["复核编号"] == conclusion["复核编号"]
        )
        assert "待解释金额结论" in mirror["原评估结果"]

    def test_estimate_respects_cap_below_cap(self, fresh_db):
        make_clause(fresh_db, code="PENA-T2", cap=600)
        conclusion, _ = flow.create_conclusion({"条款编号": "PENA-T2", "责任主体": "甲方"})
        amount, _ = flow.estimate_amount(conclusion["id"], {"采用天数": 4})
        assert amount["估算金额"] == 400  # 未触顶时按实际天数

    def test_generic_action_is_blocked_for_flow_only_status(self, fresh_db):
        make_clause(fresh_db, code="PENA-T3")
        conclusion, _ = flow.create_conclusion({"条款编号": "PENA-T3", "责任主体": "甲方"})
        from app.services import SERVICES
        result, msg = SERVICES["penalty_amount"].run_action(conclusion["id"], "签核确认")
        assert result is None
        assert "流程" in msg

    def test_generic_create_is_blocked_for_conclusion_and_todo(self, fresh_db):
        from app.services import SERVICES
        result, missing = SERVICES["penalty_amount"].create_entry({"结论编号": "X"})
        assert result is None and missing
        result, missing = SERVICES["penalty_settlement"].create_entry({"待办编号": "Y"})
        assert result is None and missing

    def test_duplicate_clause_and_pending_conflict_are_rejected(self, fresh_db):
        from app.services import SERVICES
        make_clause(fresh_db, code="PENA-T10")
        # 同一条款同一主体不能重复登记。
        result, missing = SERVICES["penalty_clause"].create_entry({
            "条款编号": "PENA-T10", "责任主体": "甲方", "日费": 100, "封顶金额": 600,
        })
        assert result is None and missing
        # 送一份待批审批后，第二份送审被拒；不存在的条款也不能送审。
        approval, _ = flow.submit_approval({
            "条款编号": "PENA-T10", "责任主体": "甲方", "计费天数": 8, "起算依据": "通知",
        })
        assert approval is not None
        result, missing = SERVICES["penalty_approval"].create_entry({
            "审批编号": "DUP", "条款编号": "PENA-T10", "责任主体": "甲方",
            "计费天数": 4, "起算依据": "更正",
        })
        assert result is None and "待批" in missing[0]
        result, missing = SERVICES["penalty_approval"].create_entry({
            "审批编号": "GHOST", "条款编号": "NO-SUCH", "责任主体": "甲方",
            "计费天数": 4, "起算依据": "更正",
        })
        assert result is None and "不存在" in missing[0]


class TestIndependentSubjects:
    def test_same_clause_two_subjects_are_settled_independently(self, fresh_db):
        make_clause(fresh_db, code="PENA-T4", subject="甲方")
        make_clause(fresh_db, code="PENA-T4", subject="乙方")

        # 仅给乙方核定审批与结论，甲方保持待办。
        approval_b, _ = flow.submit_approval({
            "条款编号": "PENA-T4", "责任主体": "乙方", "计费天数": 8,
            "起算依据": "交付通知", "申请类型": "初始",
        })
        decided, _ = flow.decide_approval(approval_b["id"], True)
        assert decided["status"] == "已批准"

        conclusion_b, _ = flow.create_conclusion({"条款编号": "PENA-T4", "责任主体": "乙方"})
        conclusion_a, _ = flow.create_conclusion({"条款编号": "PENA-T4", "责任主体": "甲方"})

        flow.estimate_amount(conclusion_b["id"], {"采用天数": 8})
        checked, msg = flow.check_expected(conclusion_b["id"], {
            "责任主体": "乙方", "起算依据": "交付通知",
        })
        assert checked is not None, msg
        signed, msg = flow.sign_amount(conclusion_b["id"])
        assert signed is not None, msg
        assert signed["核定金额"] == 600  # 8 天 × 100 = 800，封顶 600

        # 甲方的金额和审批保持待办，且查不到甲方已结算金额。
        amount_a = amount_row(fresh_db, "PENA-T4", "甲方")
        assert amount_a["当前状态"] == "待解释"
        assert flow.settled_amounts("PENA-T4", "甲方") == []

        # 乙方的签核不能替甲方结算。
        settled = flow.settled_amounts("PENA-T4")
        assert {item["责任主体"] for item in settled} == {"乙方"}
        assert settled[0]["签核快照"]["采用审批id"] == approval_b["id"]

        # 没有审批的甲方不能签核。
        result, _ = flow.estimate_amount(conclusion_a["id"], {"采用天数": 10})
        assert result["估算金额"] == 600
        flow.check_expected(conclusion_a["id"], {})
        blocked, _ = flow.sign_amount(conclusion_a["id"])
        assert blocked is None


class TestCorrectionWhilePending:
    def _prepare_signed_eight_day_basis(self, fresh_db, code="PENA-T5"):
        make_clause(fresh_db, code=code)
        initial, _ = flow.submit_approval({
            "条款编号": code, "责任主体": "甲方", "计费天数": 8,
            "起算依据": "交付通知补录日期", "申请类型": "初始",
        })
        flow.decide_approval(initial["id"], True)
        conclusion, _ = flow.create_conclusion({"条款编号": code, "责任主体": "甲方"})
        flow.estimate_amount(conclusion["id"], {"采用天数": 8})
        flow.check_expected(conclusion["id"], {"责任主体": "甲方", "起算依据": "交付通知补录日期"})
        return initial, conclusion

    def test_sign_now_shows_eight_day_basis_and_six_hundred(self, fresh_db):
        initial, conclusion = self._prepare_signed_eight_day_basis(fresh_db, "PENA-T5")

        # 法务把 4 天更正送审，停在待批；复核员已经核对预计金额。
        correction, msg = flow.submit_approval({
            "条款编号": "PENA-T5", "责任主体": "甲方", "计费天数": 4,
            "起算依据": "更正后的交付确认日期", "申请类型": "更正",
        })
        assert correction is not None, msg
        assert correction["status"] == "待批"

        # 直接提交同一笔金额确认：当场核定，显示 8 天依据和 600。
        signed, msg = flow.sign_amount(conclusion["id"])
        assert signed is not None, msg
        assert signed["当前状态"] == "已签核"
        assert signed["核定金额"] == 600
        assert signed["签核快照"]["计费天数"] == 8
        assert signed["签核快照"]["采用审批编号"] == initial["审批编号"]

        # 回查指向 8 天审批；4 天新解释在批准前尚未产生。
        detail = flow.trace_conclusion(conclusion["id"])
        assert detail["签核快照"]["采用审批id"] == initial["id"]
        assert all(item["状态"] in ("已批准", "待批") for item in detail["审批记录"])

    def test_hold_keeps_todo_marks_blocker_and_has_no_settled_amount(self, fresh_db):
        initial, conclusion = self._prepare_signed_eight_day_basis(fresh_db, "PENA-T6")
        correction, _ = flow.submit_approval({
            "条款编号": "PENA-T6", "责任主体": "甲方", "计费天数": 4,
            "起算依据": "更正后的交付确认日期", "申请类型": "更正",
        })

        held, msg = flow.hold_amount(conclusion["id"], {})
        assert held is not None, msg
        assert held["当前状态"] == "暂缓"
        assert held["阻塞申请"] == correction["审批编号"]

        # 待办保留可继续签核，并标出阻塞它的更正申请。
        todo = todo_row(fresh_db, "PENA-T6", "甲方")
        assert todo["待办状态"] == "暂缓"
        assert todo["阻塞申请"] == correction["审批编号"]
        assert todo["已核对预计金额"] is True  # 已完成的核对被保留

        # 暂缓期间查不到已结算金额。
        assert flow.settled_amounts("PENA-T6", "甲方") == []

        # 待批期间恢复会被拒绝。
        result, _ = flow.resume_amount(conclusion["id"])
        assert result is None

        # 暂缓状态下不能直接签核，须先恢复待签。
        blocked, message = flow.sign_amount(conclusion["id"])
        assert blocked is None
        assert "暂缓" in message


class TestAfterCorrectionApproved:
    def test_held_todo_resumes_and_signs_four_hundred_on_four_days(self, fresh_db):
        make_clause(fresh_db, code="PENA-T7")
        initial, _ = flow.submit_approval({
            "条款编号": "PENA-T7", "责任主体": "甲方", "计费天数": 8,
            "起算依据": "交付通知补录日期", "申请类型": "初始",
        })
        flow.decide_approval(initial["id"], True)
        conclusion, _ = flow.create_conclusion({"条款编号": "PENA-T7", "责任主体": "甲方"})
        flow.estimate_amount(conclusion["id"], {"采用天数": 8})
        flow.check_expected(conclusion["id"], {})

        correction, _ = flow.submit_approval({
            "条款编号": "PENA-T7", "责任主体": "甲方", "计费天数": 4,
            "起算依据": "更正后的交付确认日期", "申请类型": "更正",
        })
        flow.hold_amount(conclusion["id"], {})

        # 批准 4 天更正：原 8 天审批失效，从原待解释金额结论继续。
        decided, msg = flow.decide_approval(correction["id"], True)
        assert decided["status"] == "已批准"
        expired = fresh_db.find("penalty_approval", initial["id"])
        assert expired["status"] == "已失效"

        resumed, msg = flow.resume_amount(conclusion["id"])
        assert resumed is not None, msg
        assert resumed["当前状态"] == "待签核"

        # 新审批生效后须按有效依据重新核对，未核对前不能签。
        blocked, _ = flow.sign_amount(conclusion["id"])
        assert blocked is None

        # 核对 4 天依据后可签 400；核对会按有效审批把预计金额从旧的 600 刷新为 400。
        rechecked, msg = flow.check_expected(conclusion["id"], {"责任主体": "甲方", "起算依据": "更正后的交付确认日期"})
        assert rechecked is not None, msg
        assert rechecked["估算金额"] == 400
        assert "刷新" in msg
        signed, msg = flow.sign_amount(conclusion["id"])
        assert signed is not None, msg
        assert signed["核定金额"] == 400
        assert signed["签核快照"]["计费天数"] == 4
        assert signed["签核快照"]["采用审批编号"] == correction["审批编号"]

        settled = flow.settled_amounts("PENA-T7", "甲方")
        assert len(settled) == 1 and settled[0]["签核金额"] == 400

    def test_signed_six_hundred_keeps_old_snapshot_new_explanation_is_separate(self, fresh_db):
        make_clause(fresh_db, code="PENA-T8")
        initial, _ = flow.submit_approval({
            "条款编号": "PENA-T8", "责任主体": "甲方", "计费天数": 8,
            "起算依据": "交付通知补录日期", "原文位置": "补充协议附件A",
            "申请类型": "初始",
        })
        flow.decide_approval(initial["id"], True)
        conclusion, _ = flow.create_conclusion({"条款编号": "PENA-T8", "责任主体": "甲方"})
        flow.estimate_amount(conclusion["id"], {"采用天数": 8})
        flow.check_expected(conclusion["id"], {})
        signed, _ = flow.sign_amount(conclusion["id"])
        assert signed["核定金额"] == 600

        correction, _ = flow.submit_approval({
            "条款编号": "PENA-T8", "责任主体": "甲方", "计费天数": 4,
            "起算依据": "更正后的交付确认日期", "原文位置": "补充协议附件B",
            "申请类型": "更正",
        })
        flow.decide_approval(correction["id"], True)

        # 已签 600 的，回查仍指向 8 天审批。
        detail_before = flow.trace_conclusion(conclusion["id"])
        assert detail_before["签核快照"]["采用审批id"] == initial["id"]

        # 4 天的新解释及原文单独可查，不能改写旧签核。
        updated, msg = flow.supplement_explanation(conclusion["id"], {
            "采用天数": 4,
            "采用审批": correction["id"],
            "起算依据": "更正后的交付确认日期",
            "原文位置": "补充协议附件B",
            "说明": "补件后重试的新解释",
        })
        assert updated is not None, msg
        assert updated["当前状态"] == "已签核"
        assert updated["核定金额"] == 600  # 旧签核金额不变
        assert updated["签核快照"]["采用审批id"] == initial["id"]
        versions = updated["解释版本"]
        assert versions[-1]["口径"] == "核定"
        assert versions[-1]["金额"] == 400
        assert versions[-1]["原文位置"] == "补充协议附件B"
        assert versions[-1]["采用审批"] == correction["id"]

        detail = flow.trace_conclusion(conclusion["id"])
        assert detail["签核快照"]["解释版本号"] == 2  # 签核版为第2版，补件版为第3版
        assert detail["解释版本"][-1]["版本号"] == 3
        # 旧签核关联的原文位置仍是附件A。
        assert detail["签核快照"]["原文位置"] == "补充协议附件A"


class TestRetryAfterSupplement:
    def test_supplement_then_retry_uses_preserved_basis(self, fresh_db):
        make_clause(fresh_db, code="PENA-T9")
        conclusion, _ = flow.create_conclusion({"条款编号": "PENA-T9", "责任主体": "甲方"})
        flow.estimate_amount(conclusion["id"], {
            "采用天数": 10, "起算依据": "疑义起始日", "原文位置": "缺页处暂估",
        })

        # 补件后重试：新增一版解释，计算依据与原文位置都保留。
        updated, msg = flow.supplement_explanation(conclusion["id"], {
            "采用天数": 6,
            "起算依据": "补件恢复的交付通知",
            "原文位置": "合同正文第8条第3款（补件）",
            "说明": "补件后重试",
        })
        assert updated is not None, msg
        assert len(updated["解释版本"]) == 2
        assert updated["解释版本"][1]["金额"] == 600
        assert updated["解释版本"][1]["原文位置"] == "合同正文第8条第3款（补件）"
        assert updated["当前状态"] == "待解释"  # 仍未获批，不能签核

        # 审批后按补件依据完成核对与签核。
        approval, _ = flow.submit_approval({
            "条款编号": "PENA-T9", "责任主体": "甲方", "计费天数": 6,
            "起算依据": "补件恢复的交付通知", "申请类型": "初始",
        })
        flow.decide_approval(approval["id"], True)
        flow.check_expected(conclusion["id"], {})
        signed, msg = flow.sign_amount(conclusion["id"])
        assert signed is not None, msg
        assert signed["核定金额"] == 600
        assert signed["签核快照"]["计费天数"] == 6


class TestBasisChangeInvalidatesCheck:
    def test_re_estimate_and_supplement_reset_checked_flag(self, fresh_db):
        make_clause(fresh_db, code="PENA-R1")
        approval, _ = flow.submit_approval({
            "条款编号": "PENA-R1", "责任主体": "甲方", "计费天数": 8,
            "起算依据": "通知", "申请类型": "初始",
        })
        flow.decide_approval(approval["id"], True)
        conclusion, _ = flow.create_conclusion({"条款编号": "PENA-R1", "责任主体": "甲方"})
        flow.estimate_amount(conclusion["id"], {"采用天数": 8})
        flow.check_expected(conclusion["id"], {})
        todo = todo_row(fresh_db, "PENA-R1", "甲方")
        assert todo["已核对预计金额"] is True

        # 重新估算后原核对作废，签核被拒绝。
        flow.estimate_amount(conclusion["id"], {"采用天数": 10})
        todo = todo_row(fresh_db, "PENA-R1", "甲方")
        assert todo["已核对预计金额"] is False
        blocked, _ = flow.sign_amount(conclusion["id"])
        assert blocked is None

        # 重新核对通过后可签。
        flow.check_expected(conclusion["id"], {})
        signed, _ = flow.sign_amount(conclusion["id"])
        assert signed is not None and signed["核定金额"] == 600

    def test_supplement_resets_check_for_unsigned_conclusion(self, fresh_db):
        make_clause(fresh_db, code="PENA-R2")
        approval, _ = flow.submit_approval({
            "条款编号": "PENA-R2", "责任主体": "甲方", "计费天数": 6,
            "起算依据": "通知", "申请类型": "初始",
        })
        flow.decide_approval(approval["id"], True)
        conclusion, _ = flow.create_conclusion({"条款编号": "PENA-R2", "责任主体": "甲方"})
        flow.estimate_amount(conclusion["id"], {"采用天数": 6})
        flow.check_expected(conclusion["id"], {})
        # 未签核前补件，新依据导致结论回到待解释、核对标记清零。
        updated, _ = flow.supplement_explanation(conclusion["id"], {
            "采用天数": 5, "起算依据": "补件依据", "原文位置": "补件位置",
        })
        assert updated["当前状态"] == "待解释"
        todo = todo_row(fresh_db, "PENA-R2", "甲方")
        assert todo["已核对预计金额"] is False
        blocked, _ = flow.sign_amount(conclusion["id"])
        assert blocked is None
