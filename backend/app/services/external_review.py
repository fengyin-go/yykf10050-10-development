"""外部复核委派领域服务。

一条委派把「合同编号 + 片段编号 + 片段版本 + 外部复核员 + 目标风险评估」绑定为
不可拆分的授权单元；外部复核员只能读取受托片段并对受托评估签字。

关键时序与凭据规则：

* 签字生效与撤权各自带单调序号，资格由「签字实际生效 vs 撤权」的先后判断，
  撤权先于签字时不存在可恢复的合法签字。
* 签字在生效一刻即落库，响应丢失、回收委派、重启都不影响已生效签字；
  同一 request_no 重放返回原凭据，绝不重复采用。
* 回收前已生效的合法签字仅可用于其绑定的原评估；换合同、换片段版本或换评估
  都会因为绑定四元组不一致而失败。
* 权限回收后，外部复核员既不能再阅览受托片段，也不能新签或继续交接。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services import SERVICES
from app.store import store

MODULE = "external_review"

# 委派状态：生效中 / 已回收（撤权）。
ACTIVE = "生效中"
REVOKED = "已回收"

META_ID = 0
SEQ_FIELD = "seq"

# 外部阅览时允许返回的字段，内部字段（确认回执、采用记录等）不随页面外发。
EXTERNAL_VISIBLE_FIELDS = [
    "id",
    "委派编号",
    "合同编号",
    "片段编号",
    "片段版本",
    "外部复核员",
    "目标评估编号",
    "风险意见",
    "status",
    "签字编号",
    "签字生效序号",
    "撤权序号",
    "交接时间",
]


class ExternalReviewService(BaseModuleService):
    """外部复核委派：独立动作流，不开放通用登记/动作入口。"""

    MODULE = MODULE
    ENTITY = "外部复核委派"
    LIST_FIELDS = [
        "委派编号", "合同编号", "片段编号", "片段版本", "外部复核员",
        "目标评估编号", "风险意见", "签字编号",
    ]
    REQUIRED_FIELDS: list[str] = []
    STATUS_ORDER = [ACTIVE, REVOKED]
    ACTION_RULES: dict[str, str] = {}

    # ------------------------------------------------------------------
    # 内部辅助
    # ------------------------------------------------------------------
    def list_entries(
        self,
        *,
        filters: dict[str, str] | None = None,
        keyword: str | None = None,
        status: str | None = None,
        page: int = 1,
        size: int = 20,
    ) -> tuple[list[dict[str, Any]], int]:
        """业务列表排除序号元数据记录，再复用基类的过滤与分页。"""
        full, _ = super().list_entries(
            filters=filters, keyword=keyword, status=status,
            page=1, size=1_000_000,
        )
        rows = [row for row in full if row["id"] != META_ID]
        start = (page - 1) * size
        return rows[start:start + size], len(rows)

    def _rows(self) -> list[dict[str, Any]]:
        return [row for row in store.rows(MODULE) if row["id"] != META_ID]

    def _meta(self, rows: list[dict[str, Any]]) -> dict[str, Any]:
        meta = next((row for row in rows if row["id"] == META_ID), None)
        if meta is None:
            meta = {"id": META_ID, SEQ_FIELD: 0}
            rows.append(meta)
        return meta

    def _next_seq(self, rows: list[dict[str, Any]]) -> int:
        meta = self._meta(rows)
        meta[SEQ_FIELD] = int(meta.get(SEQ_FIELD, 0)) + 1
        return meta[SEQ_FIELD]

    def _find(self, delegation_id: int) -> dict[str, Any] | None:
        return next(
            (row for row in self._rows() if int(row["id"]) == int(delegation_id)),
            None,
        )

    def _active_for_tuple(
        self,
        reviewer: str,
        contract_code: str,
        fragment_code: str,
        fragment_version: str,
        target_evaluation_no: str,
    ) -> dict[str, Any] | None:
        return next(
            (
                row for row in self._rows()
                if row.get("status") == ACTIVE
                and row.get("外部复核员") == reviewer
                and row.get("合同编号") == contract_code
                and row.get("片段编号") == fragment_code
                and row.get("片段版本") == fragment_version
                and row.get("目标评估编号") == target_evaluation_no
            ),
            None,
        )

    @staticmethod
    def _fail(message: str) -> tuple[None, str]:
        return None, message

    # ------------------------------------------------------------------
    # 内部人员接口
    # ------------------------------------------------------------------
    def list_all(self) -> list[dict[str, Any]]:
        """内部台账：返回全部委派（含已回收），元数据记录除外。"""
        with store.edit(MODULE):
            return [dict(row) for row in self._rows()]

    def create_delegation(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        required = [
            "合同编号", "片段编号", "片段版本", "外部复核员",
            "目标评估编号", "风险意见",
        ]
        missing = [field for field in required if not str(values.get(field) or "").strip()]
        if missing:
            return self._fail(f"缺少必填字段：{'、'.join(missing)}")

        with store.edit(MODULE):
            rows = self._rows()
            duplicate = self._active_for_tuple(
                str(values["外部复核员"]).strip(),
                str(values["合同编号"]).strip(),
                str(values["片段编号"]).strip(),
                str(values["片段版本"]).strip(),
                str(values["目标评估编号"]).strip(),
            )
            if duplicate is not None:
                return self._fail(
                    f"同一合同/片段版本/复核员/目标评估已存在生效委派 {duplicate['委派编号']}"
                )

            next_id = max((int(row["id"]) for row in rows), default=0) + 1
            delegation_no = f"DLG-{next_id:04d}"
            entry = {
                "id": next_id,
                "委派编号": delegation_no,
                "合同编号": str(values["合同编号"]).strip(),
                "片段编号": str(values["片段编号"]).strip(),
                "片段版本": str(values["片段版本"]).strip(),
                "外部复核员": str(values["外部复核员"]).strip(),
                "目标评估编号": str(values["目标评估编号"]).strip(),
                "风险意见": str(values["风险意见"]).strip(),
                "status": ACTIVE,
                "pending": True,
                "abnormal": False,
                # 撤权
                "撤权序号": None,
                "撤权时间": None,
                # 已生效签字（一条委派至多一份合法签字）
                "签字编号": None,
                "签字意见": None,
                "签字生效序号": None,
                "签字时间": None,
                "签字请求号": None,
                # 下游交接
                "交接时间": None,
                "交接记录": [],
                # 合法签字的采用情况（只能被原评估采用一次）
                "采用评估编号": None,
                "采用序号": None,
                "采用记录": [],
                # 全量审计轨迹：每一次外部请求都留痕，丢回包/重启可据此接回
                "审计轨迹": [],
            }
            store.rows(MODULE).append(entry)
            return entry, f"委派 {delegation_no} 已登记并生效"

    def revoke_delegation(
        self, delegation_id: int, *, operator: str = "内部人员"
    ) -> tuple[dict[str, Any] | None, str]:
        with store.edit(MODULE):
            entry = self._find(delegation_id)
            if entry is None:
                return self._fail(f"委派 {delegation_id} 不存在或已归档")
            if entry["status"] == REVOKED:
                # 撤权幂等：重复回收不产生新的撤权序号。
                return entry, f"委派 {entry['委派编号']} 已处于回收状态"
            seq = self._next_seq(store.rows(MODULE))
            entry["撤权序号"] = seq
            entry["撤权时间"] = seq
            entry["status"] = REVOKED
            entry["pending"] = False
            entry["abnormal"] = True
            entry["审计轨迹"].append({
                "seq": seq, "event": "撤权", "operator": operator,
            })
            # 回收前已生效的签字保留在原记录上，仅可继续用于绑定的原评估，
            # 外部阅览与新签在下面的外部接口中被状态校验拒绝。
            return entry, f"委派 {entry['委派编号']} 已回收"

    def confirm_evaluation(
        self,
        delegation_id: int,
        target_evaluation_no: str,
        confirm_no: str,
        *,
        operator: str = "内部人员",
    ) -> tuple[dict[str, Any] | None, str]:
        """内部人员直接从原风险评估确认，核验并接回已生效签字，且只采用一次。"""
        with store.edit(MODULE):
            entry = self._find(delegation_id)
            if entry is None:
                return self._fail(f"委派 {delegation_id} 不存在或已归档")
            if not str(confirm_no or "").strip():
                return self._fail("缺少确认编号")
            confirm_no = str(confirm_no).strip()

            if entry.get("目标评估编号") != str(target_evaluation_no or "").strip():
                return self._fail("目标评估与委派绑定的原评估不一致，禁止复用该签字")
            if entry.get("签字生效序号") is None:
                return self._fail("委派尚无生效签字，无法核验确认")

            signature_seq = int(entry["签字生效序号"])
            revoke_seq = entry.get("撤权序号")
            if revoke_seq is not None and int(revoke_seq) < signature_seq:
                # 撤权先于签字生效：在途签字不具备资格，无合法签字可恢复。
                return self._fail("撤权先生效，在途签字不具备资格，无合法签字可接回")

            # 已采用：重复内部确认只接回同一凭据，绝不重复采用。
            if entry.get("采用序号") is not None:
                entry["审计轨迹"].append({
                    "seq": int(entry["采用序号"]), "event": "重复内部确认",
                    "confirm_no": confirm_no, "operator": operator,
                    "reused_signature": entry["签字编号"],
                })
                return entry, (
                    f"签字 {entry['签字编号']} 已由确认 {entry['采用记录'][-1]} 采用，"
                    "本次仅接回原凭据，未重复采用"
                )

            seq = self._next_seq(store.rows(MODULE))
            entry["采用评估编号"] = entry["目标评估编号"]
            entry["采用序号"] = seq
            entry["采用记录"].append(confirm_no)
            entry["审计轨迹"].append({
                "seq": seq, "event": "内部确认采用签字",
                "confirm_no": confirm_no, "operator": operator,
                "signature": entry["签字编号"],
            })
            evaluation_id = self._evaluation_id(entry["目标评估编号"])

        # 风险评估状态流转只在其自身模块内完成，避免在同一事务里嵌套写锁。
        if evaluation_id is not None:
            risk_service = SERVICES.get("risk_result")
            if risk_service is not None:
                risk_service.run_action(evaluation_id, "评估确认")
        return entry, f"原评估 {entry['目标评估编号']} 已核验合法签字并确认，采用一次"

    @staticmethod
    def _evaluation_id(evaluation_no: str) -> int | None:
        risk_service = SERVICES.get("risk_result")
        if risk_service is None:
            return None
        for row in risk_service.list_entries(page=1, size=1_000_000)[0]:
            if row.get("评估编号") == evaluation_no:
                return int(row["id"])
        return None

    # ------------------------------------------------------------------
    # 外部复核员接口（读取范围只含受托片段；回收后一律拒绝）
    # ------------------------------------------------------------------
    def _visible_view(self, entry: dict[str, Any]) -> dict[str, Any]:
        return {field: entry.get(field) for field in EXTERNAL_VISIBLE_FIELDS}

    def external_scope(
        self, reviewer: str
    ) -> tuple[list[dict[str, Any]] | None, str]:
        """外部复核员打开页面：只返回其名下且仍生效的受托片段。"""
        if not str(reviewer or "").strip():
            return self._fail("缺少外部复核员标识")
        reviewer = str(reviewer).strip()
        with store.edit(MODULE):
            items = [
                self._visible_view(row)
                for row in self._rows()
                if row.get("外部复核员") == reviewer and row.get("status") == ACTIVE
            ]
        return items, "ok"

    def external_get(
        self, delegation_id: int, reviewer: str
    ) -> tuple[dict[str, Any] | None, str]:
        """外部复核员查看单条委派；非本人或已回收等同无权限，不泄露存在性。"""
        if not str(reviewer or "").strip():
            return self._fail("缺少外部复核员标识")
        with store.edit(MODULE):
            entry = self._find(delegation_id)
            if (
                entry is None
                or entry.get("外部复核员") != str(reviewer).strip()
                or entry.get("status") != ACTIVE
            ):
                return self._fail("无权阅览该片段或委派已回收")
            return self._visible_view(entry), "ok"

    def external_sign(
        self,
        delegation_id: int,
        reviewer: str,
        opinion: str,
        request_no: str,
        *,
        contract_code: str | None = None,
        fragment_code: str | None = None,
        fragment_version: str | None = None,
        target_evaluation_no: str | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        """外部复核员签字；签字生效与撤权按序号定资格，request_no 保证幂等。"""
        if not str(request_no or "").strip():
            return self._fail("缺少签字请求号")
        request_no = str(request_no).strip()
        with store.edit(MODULE):
            entry = self._find(delegation_id)
            if (
                entry is None
                or entry.get("外部复核员") != str(reviewer or "").strip()
            ):
                return self._fail("委派不存在或不属于该外部复核员")
            # 回收后拒绝新签（旧页面同样失效）。
            if entry.get("status") != ACTIVE:
                return self._fail("委派已回收，拒绝新签")

            # 绑定四元组必须完全一致：换合同、换片段版本、换评估均拒绝。
            tuple_checks = {
                "合同编号": contract_code,
                "片段编号": fragment_code,
                "片段版本": fragment_version,
                "目标评估编号": target_evaluation_no,
            }
            for field, supplied in tuple_checks.items():
                if supplied is not None and str(supplied).strip() != entry.get(field):
                    return self._fail(f"{field}与委派绑定不一致，禁止越权签字")

            # 已生效签字：同一请求号重放返回原凭据（响应丢失场景），
            # 换新请求号则判定为重复签字并拒绝，保证只采用一份。
            if entry.get("签字生效序号") is not None:
                if entry.get("签字请求号") == request_no:
                    entry["审计轨迹"].append({
                        "seq": int(entry["签字生效序号"]),
                        "event": "签字响应重放", "request_no": request_no,
                        "reused_signature": entry["签字编号"],
                    })
                    return self._visible_view(entry), (
                        f"签字 {entry['签字编号']} 已生效，返回原凭据，未重复采用"
                    )
                return self._fail("该委派已存在生效签字，禁止重复签字")

            if str(opinion or "").strip() != entry.get("风险意见"):
                return self._fail("签字意见必须与受托风险意见保持一致")

            seq = self._next_seq(store.rows(MODULE))
            signature_no = f"SIG-{int(entry['id']):04d}-{seq:04d}"
            entry["签字编号"] = signature_no
            entry["签字意见"] = str(opinion).strip()
            entry["签字生效序号"] = seq
            entry["签字时间"] = seq
            entry["签字请求号"] = request_no
            entry["审计轨迹"].append({
                "seq": seq, "event": "签字生效",
                "request_no": request_no, "signature": signature_no,
                "opinion": entry["签字意见"],
            })
            return self._visible_view(entry), f"签字 {signature_no} 已生效"

    def external_handover(
        self, delegation_id: int, reviewer: str, *, packet_no: str = ""
    ) -> tuple[dict[str, Any] | None, str]:
        """外部复核员交回已生效签字；回收后拒绝交接，内部仍可自行接回。"""
        with store.edit(MODULE):
            entry = self._find(delegation_id)
            if (
                entry is None
                or entry.get("外部复核员") != str(reviewer or "").strip()
            ):
                return self._fail("委派不存在或不属于该外部复核员")
            if entry.get("status") != ACTIVE:
                return self._fail("委派已回收，外部交接通道关闭")
            if entry.get("签字生效序号") is None:
                return self._fail("尚无生效签字，无法交接")
            if entry.get("交接时间") is not None:
                return entry, f"签字 {entry['签字编号']} 已完成交接，请勿重复交回"
            seq = self._next_seq(store.rows(MODULE))
            entry["交接时间"] = seq
            entry["交接记录"].append(str(packet_no or f"PKT-{seq:04d}"))
            entry["审计轨迹"].append({
                "seq": seq, "event": "签字交接",
                "packet": entry["交接记录"][-1], "signature": entry["签字编号"],
            })
            return entry, f"签字 {entry['签字编号']} 已交回"
