# 外部复核委派测试：按合同/片段限定的签字授权、撤权时序与合法签字接回。
from app.services import SERVICES
from app.services.external_review import ACTIVE, REVOKED, ExternalReviewService
from app.store import store


REVIEWER = "外部复核员E"
OPINION = "中风险-条款表述模糊需人工确认"


def make_delegation(svc, **overrides):
    values = {
        "合同编号": "C7-乙合同",
        "片段编号": "C7",
        "片段版本": "v1",
        "外部复核员": REVIEWER,
        "目标评估编号": "RISK-YI-C7-V1",
        "风险意见": OPINION,
    }
    values.update(overrides)
    entry, message = svc.create_delegation(values)
    assert entry is not None, message
    return entry


class TestExternalReviewScope:
    def test_reviewer_only_sees_delegated_fragment(self):
        svc = ExternalReviewService()
        # 甲、乙都登记同号片段 C7，但只把乙的原评估委派给外部复核员；
        # 甲的同号片段从未委派，因此不存在任何指向甲评估的授权记录。
        yi = make_delegation(svc)

        items, message = svc.external_scope(REVIEWER)
        assert message == "ok"
        assert len(items) == 1
        only = items[0]
        assert only["id"] == yi["id"]
        assert only["合同编号"] == "C7-乙合同"
        assert only["片段编号"] == "C7"
        # 外部视图不暴露内部采用/审计字段。
        assert "采用记录" not in only and "审计轨迹" not in only

        # 外部复核员无法查看甲的评估，也无法给甲签字。
        jia_like_id = 99999
        assert svc.external_get(jia_like_id, REVIEWER)[0] is None
        signed, msg = svc.external_sign(
            jia_like_id, REVIEWER, OPINION, "REQ-JIA",
            contract_code="C7-甲合同", target_evaluation_no="RISK-JIA-C7-V1",
        )
        assert signed is None

    def test_other_reviewer_cannot_read_or_sign(self):
        svc = ExternalReviewService()
        delegation = make_delegation(svc)
        assert svc.external_get(delegation["id"], "其他外部人员")[0] is None
        signed, _ = svc.external_sign(delegation["id"], "其他外部人员", OPINION, "REQ-X")
        assert signed is None


class TestSignatureRecovery:
    def test_lost_response_keeps_valid_signature_and_internal_confirm_once(self):
        svc = ExternalReviewService()
        delegation = make_delegation(svc)

        # 乙签字成功，随后“响应丢失”：调用方拿不到回执，但签字已落库生效。
        signed, message = svc.external_sign(
            delegation["id"], REVIEWER, OPINION, "REQ-100"
        )
        assert signed is not None
        signature_no = signed["签字编号"]
        assert signed["签字生效序号"] == 1

        # 同一请求号重放（丢回包后重试）：接回同一份签字，不产生第二份。
        replay, replay_msg = svc.external_sign(
            delegation["id"], REVIEWER, OPINION, "REQ-100"
        )
        assert replay is not None and replay["签字编号"] == signature_no
        assert "未重复采用" in replay_msg

        # 换新请求号重复签字必须被拒绝。
        again, _ = svc.external_sign(delegation["id"], REVIEWER, OPINION, "REQ-101")
        assert again is None

        # 回收委派并“重启”（重新从仓库读取记录），外部旧页面失效。
        revoked, _ = svc.revoke_delegation(delegation["id"])
        assert revoked["status"] == REVOKED
        reloaded = svc.get_entry(delegation["id"])
        assert reloaded["撤权序号"] == 2 and reloaded["签字编号"] == signature_no

        assert svc.external_get(delegation["id"], REVIEWER)[0] is None
        assert svc.external_sign(
            delegation["id"], REVIEWER, OPINION, "REQ-102"
        )[0] is None

        # 内部人员直接从乙的原风险评估确认，不依赖外部再次发送。
        confirmed, confirm_msg = svc.confirm_evaluation(
            delegation["id"], "RISK-YI-C7-V1", "CONF-001"
        )
        assert confirmed is not None
        assert confirmed["采用评估编号"] == "RISK-YI-C7-V1"
        assert confirmed["采用记录"] == ["CONF-001"]
        assert confirmed["签字编号"] == signature_no

        # 重复内部确认：接回同一凭据，采用记录仍然只有一份。
        again_confirmed, again_msg = svc.confirm_evaluation(
            delegation["id"], "RISK-YI-C7-V1", "CONF-002"
        )
        assert again_confirmed is not None
        assert again_confirmed["采用记录"] == ["CONF-001"]
        assert "未重复采用" in again_msg

    def test_signature_idempotent_across_restart(self):
        svc = ExternalReviewService()
        delegation = make_delegation(svc)
        signed, _ = svc.external_sign(delegation["id"], REVIEWER, OPINION, "REQ-200")
        signature_no = signed["签字编号"]

        # 模拟重启：新建服务实例并重新打开同一持久化仓库。
        restarted_service = ExternalReviewService()
        replay, _ = restarted_service.external_sign(
            delegation["id"], REVIEWER, OPINION, "REQ-200"
        )
        assert replay["签字编号"] == signature_no
        assert restarted_service.external_sign(
            delegation["id"], REVIEWER, OPINION, "REQ-201"
        )[0] is None


class TestBindingIsolation:
    def test_same_opinion_rejected_for_other_contract_or_version(self):
        svc = ExternalReviewService()
        v1 = make_delegation(svc)

        # 用同一意见尝试确认甲的同号片段：没有甲的委派，直接拒绝。
        assert svc.confirm_evaluation(
            v1["id"], "RISK-JIA-C7-V1", "CONF-JIA"
        )[0] is None

        # 乙的另一个片段版本：另立委派，原签字不得跨版本复用。
        v2 = make_delegation(
            svc, 片段版本="v2", 目标评估编号="RISK-YI-C7-V2"
        )
        assert svc.confirm_evaluation(
            v1["id"], "RISK-YI-C7-V2", "CONF-V2"
        )[0] is None
        assert svc.confirm_evaluation(
            v2["id"], "RISK-YI-C7-V1", "CONF-V1"
        )[0] is None

        # 签字时绑定四元组任一不一致都拒绝。
        assert svc.external_sign(
            v2["id"], REVIEWER, OPINION, "REQ-V", fragment_version="v1"
        )[0] is None
        assert svc.external_sign(
            v2["id"], REVIEWER, OPINION, "REQ-C", contract_code="C7-甲合同"
        )[0] is None

        # 意见不一致同样拒绝：签字归属必须与受托风险意见对应。
        assert svc.external_sign(
            v2["id"], REVIEWER, "另一份风险意见", "REQ-OP"
        )[0] is None

    def test_duplicate_active_delegation_rejected(self):
        svc = ExternalReviewService()
        make_delegation(svc)
        duplicate, message = svc.create_delegation({
            "合同编号": "C7-乙合同", "片段编号": "C7", "片段版本": "v1",
            "外部复核员": REVIEWER, "目标评估编号": "RISK-YI-C7-V1",
            "风险意见": OPINION,
        })
        assert duplicate is None and "已存在生效委派" in message


class TestRevokeOrdering:
    def test_revoke_before_sign_has_no_recoverable_signature(self):
        svc = ExternalReviewService()
        delegation = make_delegation(svc)

        # 撤权先到达，在途签字随后到达：交换生效顺序后无合法签字。
        revoked, _ = svc.revoke_delegation(delegation["id"])
        assert revoked["撤权序号"] == 1

        signed, sign_msg = svc.external_sign(
            delegation["id"], REVIEWER, OPINION, "REQ-LATE"
        )
        assert signed is None and "已回收" in sign_msg

        confirmed, confirm_msg = svc.confirm_evaluation(
            delegation["id"], "RISK-YI-C7-V1", "CONF-LATE"
        )
        assert confirmed is None and "无生效签字" in confirm_msg

        fresh = svc.get_entry(delegation["id"])
        assert fresh["签字编号"] is None and fresh["采用序号"] is None

    def test_sign_before_revoke_remains_usable_only_for_original(self):
        svc = ExternalReviewService()
        delegation = make_delegation(svc)
        signed, _ = svc.external_sign(delegation["id"], REVIEWER, OPINION, "REQ-OK")
        sign_seq = signed["签字生效序号"]
        revoked, _ = svc.revoke_delegation(delegation["id"])
        # 签字生效序号早于撤权序号，资格成立。
        assert sign_seq < revoked["撤权序号"]

        # 回收后外部通道关闭，但内部仍可据同一委派接回原签字。
        assert svc.external_get(delegation["id"], REVIEWER)[0] is None
        confirmed, _ = svc.confirm_evaluation(
            delegation["id"], "RISK-YI-C7-V1", "CONF-OK"
        )
        assert confirmed is not None
        assert confirmed["采用评估编号"] == "RISK-YI-C7-V1"
        # 回收前生效签字不得挪用于其他评估。
        assert svc.confirm_evaluation(
            delegation["id"], "RISK-OTHER", "CONF-OTHER"
        )[0] is None


class TestHandover:
    def test_handover_requires_signature_and_blocks_after_revoke(self):
        svc = ExternalReviewService()
        delegation = make_delegation(svc)

        # 未签字不能交接。
        assert svc.external_handover(delegation["id"], REVIEWER)[0] is None

        svc.external_sign(delegation["id"], REVIEWER, OPINION, "REQ-H")
        handed, message = svc.external_handover(
            delegation["id"], REVIEWER, packet_no="PKT-9"
        )
        assert handed is not None and "已交回" in message
        assert handed["交接记录"] == ["PKT-9"]

        # 重复交回不产生第二条交接记录。
        again, _ = svc.external_handover(
            delegation["id"], REVIEWER, packet_no="PKT-10"
        )
        assert again["交接记录"] == ["PKT-9"]

        # 交接完成后再回收，内部确认依然能接回且只采用一次。
        svc.revoke_delegation(delegation["id"])
        assert svc.external_handover(delegation["id"], REVIEWER)[0] is None
        confirmed, _ = svc.confirm_evaluation(
            delegation["id"], "RISK-YI-C7-V1", "CONF-H"
        )
        assert confirmed is not None and confirmed["采用记录"] == ["CONF-H"]

    def test_confirm_marks_original_risk_evaluation(self):
        svc = ExternalReviewService()
        risk_service = SERVICES["risk_result"]
        # 登记一条与委派目标评估编号一致的风险评估。
        entry, missing = risk_service.create_entry({
            "评估编号": "RISK-YI-C7-V1", "条款编号": "C7", "风险等级": "中",
        })
        assert entry is not None and not missing
        evaluation_id = entry["id"]

        delegation = make_delegation(svc)
        svc.external_sign(delegation["id"], REVIEWER, OPINION, "REQ-R")
        confirmed, _ = svc.confirm_evaluation(
            delegation["id"], "RISK-YI-C7-V1", "CONF-R"
        )
        assert confirmed is not None
        assert risk_service.get_entry(evaluation_id)["status"] == "已确认"


class TestModuleIntegration:
    def test_external_review_registered_in_store_overview(self):
        assert "external_review" in store.module_names()
        svc = ExternalReviewService()
        # 元数据记录不参与业务列表。
        assert svc.list_entries() == ([], 0)
        make_delegation(svc)
        items, total = svc.list_entries()
        assert total == 1 and items[0]["status"] == ACTIVE
        overview = store.overview()
        assert any(m["name"] == "external_review" for m in overview["modules"])
