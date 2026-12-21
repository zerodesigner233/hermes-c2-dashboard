"""订单状态机（PT-02，契约：docs/adr/0006-store-state-machine.md §1）。

7 状态 × 11 事件；非法跳转抛 IllegalTransitionError（409），由调用方写审计 `order.transition_illegal`。
本模块是纯函数式核心（无 DB），DB 变更与审计在 payments.py。
"""
from __future__ import annotations

from enum import StrEnum

from hermes_platform.errors import HermesError


class OrderState(StrEnum):
    PENDING_PAYMENT = "PENDING_PAYMENT"
    PAID = "PAID"
    DELIVERED = "DELIVERED"
    REFUND_REQUESTED = "REFUND_REQUESTED"
    REFUNDED = "REFUNDED"
    CANCELLED = "CANCELLED"
    EXPIRED = "EXPIRED"


class OrderEvent(StrEnum):
    ORDER_CREATE = "ORDER_CREATE"
    PAYMENT_CONFIRMED = "PAYMENT_CONFIRMED"
    PAYMENT_FAILED = "PAYMENT_FAILED"
    CANCEL = "CANCEL"
    EXPIRE = "EXPIRE"
    FULFILL = "FULFILL"
    REFUND_REQUEST = "REFUND_REQUEST"
    REFUND_APPROVED = "REFUND_APPROVED"
    REFUND_REJECTED = "REFUND_REJECTED"
    ADMIN_MARK_PAID = "ADMIN_MARK_PAID"
    ADMIN_REFUND = "ADMIN_REFUND"


class IllegalTransitionError(HermesError):
    code = "ILLEGAL_TRANSITION"
    http_status = 409


TERMINAL_STATES: frozenset[OrderState] = frozenset({OrderState.REFUNDED, OrderState.CANCELLED, OrderState.EXPIRED})
REFUND_FROM_STATES: frozenset[OrderState] = frozenset({OrderState.PAID, OrderState.DELIVERED})

# 状态 × 事件 → 目标状态（不含 REFUND_REJECTED：它回到 refund_from_state）
TRANSITIONS: dict[tuple[OrderState, OrderEvent], OrderState] = {
    (OrderState.PENDING_PAYMENT, OrderEvent.PAYMENT_CONFIRMED): OrderState.PAID,
    (OrderState.PENDING_PAYMENT, OrderEvent.PAYMENT_FAILED): OrderState.CANCELLED,
    (OrderState.PENDING_PAYMENT, OrderEvent.CANCEL): OrderState.CANCELLED,
    (OrderState.PENDING_PAYMENT, OrderEvent.EXPIRE): OrderState.EXPIRED,
    (OrderState.PENDING_PAYMENT, OrderEvent.ADMIN_MARK_PAID): OrderState.PAID,
    (OrderState.PAID, OrderEvent.FULFILL): OrderState.DELIVERED,
    (OrderState.PAID, OrderEvent.REFUND_REQUEST): OrderState.REFUND_REQUESTED,
    (OrderState.PAID, OrderEvent.ADMIN_REFUND): OrderState.REFUNDED,
    (OrderState.DELIVERED, OrderEvent.REFUND_REQUEST): OrderState.REFUND_REQUESTED,
    (OrderState.DELIVERED, OrderEvent.ADMIN_REFUND): OrderState.REFUNDED,
    (OrderState.REFUND_REQUESTED, OrderEvent.REFUND_APPROVED): OrderState.REFUNDED,
    (OrderState.REFUND_REQUESTED, OrderEvent.ADMIN_REFUND): OrderState.REFUNDED,
}


def transition(
    current: OrderState | None,
    event: OrderEvent,
    *,
    refund_from_state: OrderState | str | None = None,
    order_no: str = "",
) -> OrderState:
    """按 ADR-0006 矩阵计算目标状态；`current=None` 表示无订单（只允许 ORDER_CREATE）。"""
    if current is None:
        if event == OrderEvent.ORDER_CREATE:
            return OrderState.PENDING_PAYMENT
        raise IllegalTransitionError(f"无订单不能应用事件 {event.value}", order_no=order_no, state="NONE", event=event.value)
    if not isinstance(current, OrderState):
        current = OrderState(current)
    if not isinstance(event, OrderEvent):
        event = OrderEvent(event)
    if current in TERMINAL_STATES:
        raise IllegalTransitionError(
            f"终态 {current.value} 之后不允许任何事件（{event.value}）", order_no=order_no, state=current.value, event=event.value
        )
    if event == OrderEvent.REFUND_REJECTED:
        if current != OrderState.REFUND_REQUESTED:
            raise IllegalTransitionError(
                f"{current.value} 状态下不能 REFUND_REJECTED", order_no=order_no, state=current.value, event=event.value
            )
        try:
            back = OrderState(refund_from_state) if refund_from_state is not None else None
        except ValueError:
            back = None
        if back not in REFUND_FROM_STATES:
            raise IllegalTransitionError(
                "REFUND_REJECTED 需要 refund_from_state ∈ {PAID, DELIVERED}",
                order_no=order_no, state=current.value, event=event.value,
            )
        return back
    target = TRANSITIONS.get((current, event))
    if target is None:
        raise IllegalTransitionError(
            f"非法跳转：{current.value} --{event.value}--> ?", order_no=order_no, state=current.value, event=event.value
        )
    return target
