"""工单状态和状态流转规则。

状态流转属于业务规则，不能只依赖前端按钮限制，否则调用者可以直接发送
HTTP 请求绕过人工审批。
"""

from typing import Literal


TicketStatus = Literal[
    "new",
    "in_progress",
    "waiting_approval",
    "resolved",
    "close",
    "rejected",
]


# 普通工单更新接口允许的状态流转。
# waiting_approval 没有普通出口，只能由人工审批工具处理。
ALLOWED_STATUS_TRANSITIONS: dict[str, frozenset[str]] = {
    "new": frozenset({"in_progress"}),
    "in_progress": frozenset({"resolved"}),
    "waiting_approval": frozenset(),
    "resolved": frozenset({"close"}),
    "close": frozenset(),
    "rejected": frozenset(),
}


def can_transition_status(current_status: str, target_status: str) -> bool:
    """判断普通更新接口是否允许从当前状态进入目标状态。"""

    if current_status == target_status:
        return True
    return target_status in ALLOWED_STATUS_TRANSITIONS.get(
        current_status,
        frozenset(),
    )
