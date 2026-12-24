"""生成认领、纠错及其最新一次状态变化的站内通知快照。"""

from collections.abc import Callable
from typing import Any


Row = dict[str, Any]

# 初始草稿为第 1 版。样本中的撤回和驳回都发生在进入审核后。
CLAIM_VERSIONS = {
    "submitted": 2, "verifying": 3, "reviewing": 4,
    "approved": 5, "rejected": 5, "withdrawn": 5,
}
CLAIM_REASONS = {
    "approved": "已核对模拟机构主页与申请人的身份。",
    "rejected": "提供的机构主页无法核实本人身份，请补充证明。",
    "withdrawn": "申请人主动撤回。",
}


def build_workflows(
    uid: Callable[[str, str | int], str],
    at: Callable[[int], str],
    accounts: dict[str, Row],
    portals: list[Row],
    achievements: list[Row],
    claim_count: int,
    correction_count: int,
) -> dict[str, list[Row]]:
    """就地设置获批门户的管理者。导入时需按业务顺序恢复状态和操作记录。"""
    claims: list[Row] = []
    corrections: list[Row] = []
    notifications: list[Row] = []

    def notify(record: Row, recipient_id: str) -> None:
        notifications.append({
            "id": uid("notification", record["id"]),
            "audit_id": record["audit_id"],
            "recipient_id": recipient_id,
            "target_id": record["id"],
            "status": record["state"],
            "created_at": record["updated_at"],
            "read_at": None,
        })

    # 保留 researcher02 供首次申请。两名合著者分别认领自己的门户。
    preset = [(1, "approved"), (5, "approved"), (3, "reviewing"), (4, "rejected")]
    extra_states = ("submitted", "verifying", "reviewing", "rejected", "withdrawn")
    for i in range(claim_count):
        if i < len(preset):
            number, state = preset[i]
        else:
            number = i + 2
            state = extra_states[(i - len(preset)) % len(extra_states)]
        applicant_id = accounts[f"researcher{number:02d}"]["id"]
        portal = portals[number - 1]
        if state == "approved":
            portal.update(owner_id=applicant_id, version=2)
        reviewed = state in ("approved", "rejected")
        homepage = f"https://scholars.example.invalid/{portal['scholar_id']}"
        claim: Row = {
            "id": uid("claim", number), "portal_id": portal["id"],
            "applicant_id": applicant_id, "state": state, "version": CLAIM_VERSIONS[state],
            "request_key": uid("claim-submit", number), "material_version": 1,
            "statement": "申请认领本人学者门户，请核对模拟机构个人主页。",
            "institution_url": homepage, "evidence_refs": [homepage], "consent": True,
            "reviewer_id": accounts[f"reviewer0{1 + i % 2}"]["id"] if reviewed else None,
            "decision_reason": CLAIM_REASONS.get(state),
            "audit_id": uid("claim-audit", number), "created_at": at(4),
            "submitted_at": at(3), "updated_at": at(3 if state == "submitted" else 2),
        }
        claims.append(claim)
        notify(claim, applicant_id)

    # 采纳会改变正式成果版本，这里保留原版本供测试执行实际修订。
    stages = ("submitted", "processing", "rejected")
    for i in range(correction_count):
        work = achievements[i]
        reporter_id = accounts[f"researcher{1 + i % 5:02d}"]["id"]
        state = stages[i % len(stages)]
        correction: Row = {
            "id": uid("correction", i + 1), "receipt_no": uid("receipt", i + 1),
            "request_key": uid("report", i + 1), "reporter_id": reporter_id,
            "target_type": "achievement", "target_id": work["id"],
            "expected_version": work["record_version"], "issue_type": "metadata",
            "reason": f"请对照来源核实《{work['title']}》的题名。",
            "evidence_ref": work["sources"][0]["source_url"], "state": state,
            "handler_id": accounts["admin"]["id"] if state != "submitted" else None,
            "decision_reason": "已复核题名，与原件一致。" if state == "rejected" else None,
            "audit_id": uid("correction-audit", i + 1), "created_at": at(4),
            "updated_at": at(4 - i % len(stages)),
        }
        corrections.append(correction)
        notify(correction, reporter_id)

    return {"claims": claims, "corrections": corrections, "notifications": notifications}
