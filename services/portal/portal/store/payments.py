"""支付回调验签 + 幂等 + 状态变更（PT-02，契约：docs/adr/0006-store-state-machine.md §2/§5）。

四层幂等：
  1) payment_events.event_id UNIQUE（INSERT OR IGNORE，DB 唯一约束）
  2) hermes_platform.idempotency.IdempotencyStore.run_once("pay:<event_id>", handler)
  3) 状态机（state_machine.transition；非法 → IllegalTransitionError 409 + 审计 order.transition_illegal）
  4) 下载令牌“仅当无有效令牌才生成”（downloads.issue_token_if_absent）
验签先于任何解析：X-Pay-Signature = hex(HMAC_SHA256(secret, f"{timestamp}.{raw_body}"))，时间窗 ±300s。
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import time
from collections.abc import Callable

from hermes_platform.audit import AuditLog
from hermes_platform.errors import HermesError
from hermes_platform.idempotency import IdempotencyStore
from hermes_platform.rbac import Role, parse_role

from .downloads import hash_token, issue_token_if_absent, revoke_tokens_for_order
from .models import PortalStore, iso_from_epoch
from .state_machine import IllegalTransitionError, OrderEvent, OrderState, transition

MAX_BODY_BYTES = 64 * 1024
SIGNATURE_TOLERANCE_S = 300
DEFAULT_PAY_SECRET = "dev_pay_secret"  # 仅 dev；生产必须设 HERMES_PAY_SECRET


class InvalidSignatureError(HermesError):
    code = "INVALID_SIGNATURE"
    http_status = 401


class StaleTimestampError(HermesError):
    code = "STALE_TIMESTAMP"
    http_status = 400


class InvalidPaymentParamsError(HermesError):
    code = "INVALID_PARAMS"
    http_status = 422


class OrderNotFoundError(HermesError):
    code = "ORDER_NOT_FOUND"
    http_status = 404


class ProductNotFoundError(HermesError):
    code = "PRODUCT_NOT_FOUND"
    http_status = 404


class ForbiddenOrderAccessError(HermesError):
    code = "FORBIDDEN"
    http_status = 403


def sign_payload(secret: str, timestamp: str, raw_body: bytes) -> str:
    """沙箱签名算法：hex(HMAC_SHA256(secret, f"{timestamp}.{raw_body}"))（测试/模拟支付方共用）。"""
    mac = hmac.new(secret.encode("utf-8"), f"{timestamp}.".encode() + raw_body, hashlib.sha256)
    return mac.hexdigest()


def verify_signature(
    secret: str,
    timestamp: str | None,
    raw_body: bytes,
    signature: str | None,
    *,
    now_epoch: float | None = None,
    tolerance_s: int = SIGNATURE_TOLERANCE_S,
) -> None:
    """先验签（401 INVALID_SIGNATURE）再校验时间窗（400 STALE_TIMESTAMP）。"""
    ts = (timestamp or "").strip()
    sig = (signature or "").strip().lower()
    if not ts or not sig:
        raise InvalidSignatureError("缺少 X-Pay-Timestamp / X-Pay-Signature")
    expected = sign_payload(secret, ts, raw_body)
    if not hmac.compare_digest(expected, sig):
        raise InvalidSignatureError("回调签名不匹配")
    try:
        ts_int = int(ts)
    except ValueError as exc:
        raise StaleTimestampError("X-Pay-Timestamp 不是 unix 秒") from exc
    now = time.time() if now_epoch is None else now_epoch
    if abs(now - ts_int) > tolerance_s:
        raise StaleTimestampError(f"回调时间戳超出 ±{tolerance_s}s 窗口")


class PaymentService:
    def __init__(
        self,
        store: PortalStore,
        audit: AuditLog,
        idem: IdempotencyStore,
        *,
        secret: str | None = None,
        now_epoch: Callable[[], float] | None = None,
        token_ttl_h: int = 72,
        max_downloads: int = 5,
    ):
        self.store = store
        self.audit = audit
        self.idem = idem
        self.secret = secret or os.environ.get("HERMES_PAY_SECRET", DEFAULT_PAY_SECRET)
        self.now: Callable[[], float] = now_epoch or time.time
        self.token_ttl_h = int(token_ttl_h)
        self.max_downloads = int(max_downloads)

    # ---------------- 内部：状态机 + 审计 ----------------
    def _apply_event(
        self,
        order: dict,
        event: OrderEvent,
        *,
        actor: str,
        role: str,
        action: str,
        request_id: str,
        now_iso: str,
    ) -> OrderState:
        order_no = order["order_no"]
        before = OrderState(order["state"])
        try:
            new_state = transition(
                before, event, refund_from_state=order["refund_from_state"], order_no=order_no
            )
        except IllegalTransitionError as exc:
            self.audit.record(
                actor=actor, role=role, action="order.transition_illegal", resource="order", resource_id=order_no,
                request_id=request_id, before={"state": before.value}, after={"state": before.value},
                event=event.value, error=str(exc),
            )
            raise
        refund_from = order["refund_from_state"]
        if new_state == OrderState.REFUND_REQUESTED:
            refund_from = before.value
        elif new_state in (OrderState.REFUNDED, OrderState.CANCELLED, OrderState.EXPIRED) or event == OrderEvent.REFUND_REJECTED:
            refund_from = None
        self.store.update_order_state(
            order_no,
            new_state.value,
            refund_from_state=refund_from,
            now_iso=now_iso,
            paid_at=now_iso if new_state == OrderState.PAID else None,
            delivered_at=now_iso if new_state == OrderState.DELIVERED else None,
        )
        self.audit.record(
            actor=actor, role=role, action=action, resource="order", resource_id=order_no, request_id=request_id,
            before={"state": before.value}, after={"state": new_state.value},
        )
        return new_state

    # ---------------- 下单 / 查询 ----------------
    def create_order(self, username: str, role: str, product_id: str | None, request_id: str = "") -> dict:
        if not isinstance(product_id, str) or not product_id.strip():
            raise InvalidPaymentParamsError("缺少 product_id")
        product = self.store.get_product(product_id.strip())
        if product is None or not int(product["active"]):
            raise ProductNotFoundError(f"商品 {product_id} 不存在或已下架", product_id=product_id)
        now = self.now()
        now_iso = iso_from_epoch(now)
        day = now_iso[:10].replace("-", "")
        with self.store.transaction():
            self.store.ensure_user(username, role)
            order_no = self.store.next_order_no(day)
            self.store.insert_order(
                order_no, username, product["product_id"], int(product["price_cents"]),
                state=OrderState.PENDING_PAYMENT.value, now_iso=now_iso,
            )
            self.audit.record(
                actor=username, role=role, action="order.created", resource="order", resource_id=order_no,
                request_id=request_id,
                after={"state": OrderState.PENDING_PAYMENT.value, "product_id": product["product_id"],
                       "amount_cents": int(product["price_cents"])},
            )
        return {
            "order_no": order_no,
            "product_id": product["product_id"],
            "amount_cents": int(product["price_cents"]),
            "state": OrderState.PENDING_PAYMENT.value,
            "pay_url": f"/store/mock-pay/{order_no}",
        }

    def get_order_for(self, order_no: str, actor: str, role: str) -> dict:
        order = self.store.get_order(order_no)
        if order is None:
            raise OrderNotFoundError(f"订单 {order_no} 不存在", order_no=order_no)
        r = parse_role(role)
        if r != Role.ADMIN and order["user_id"] != actor:
            raise ForbiddenOrderAccessError("只能查看自己的订单", order_no=order_no)
        return order

    # ---------------- 支付回调 ----------------
    def handle_webhook(self, raw_body: bytes, timestamp: str | None, signature: str | None, request_id: str = "") -> dict:
        if not raw_body or len(raw_body) > MAX_BODY_BYTES:
            raise InvalidPaymentParamsError("回调 body 为空或过大（上限 64KB）")
        now = self.now()
        verify_signature(self.secret, timestamp, raw_body, signature, now_epoch=now)
        try:
            payload = json.loads(raw_body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise InvalidPaymentParamsError("回调 body 不是合法 JSON") from exc
        if not isinstance(payload, dict):
            raise InvalidPaymentParamsError("回调 body 必须是 JSON 对象")
        event_id = str(payload.get("event_id") or "").strip()[:80]
        order_no = str(payload.get("order_no") or "").strip()[:40]
        status = str(payload.get("status") or "").strip()
        amount = payload.get("amount_cents")
        if not event_id or not order_no or status not in ("paid", "failed"):
            raise InvalidPaymentParamsError("缺少 event_id/order_no 或 status 非法（只允许 paid/failed）")
        if isinstance(amount, bool) or not isinstance(amount, int) or amount <= 0:
            raise InvalidPaymentParamsError("amount_cents 必须是正整数")
        now_iso = iso_from_epoch(now)

        # 第 1 层：event_id UNIQUE（INSERT OR IGNORE）
        new_row = self.store.insert_payment_event(
            event_id, order_no, status, amount, json.dumps(payload, ensure_ascii=False), now_iso
        )
        self.audit.record(
            actor="payment_webhook", role="service", action="payment.received", resource="order",
            resource_id=order_no, request_id=request_id,
            after={"event_id": event_id, "status": status, "amount_cents": amount, "new_row": new_row},
        )

        event = OrderEvent.PAYMENT_CONFIRMED if status == "paid" else OrderEvent.PAYMENT_FAILED
        issued: dict[str, str] = {}

        def handler() -> dict:
            # 第 2 层 run_once 内：读订单 → 状态机 → 令牌
            order = self.store.get_order(order_no)
            if order is None:
                raise OrderNotFoundError(f"订单 {order_no} 不存在", order_no=order_no)
            if int(amount) != int(order["amount_cents"]):
                raise InvalidPaymentParamsError("金额与订单不一致", expected=order["amount_cents"], got=amount)
            state = OrderState(order["state"])
            if status == "paid" and state in (OrderState.CANCELLED, OrderState.EXPIRED):
                self.audit.record(
                    actor="payment_webhook", role="service", action="payment.late_on_closed", resource="order",
                    resource_id=order_no, request_id=request_id, before={"state": state.value},
                    after={"state": state.value, "event_id": event_id},
                )
                raise IllegalTransitionError(
                    f"{state.value} 订单收到晚到支付（{event_id}）", order_no=order_no, state=state.value, event=event.value
                )
            if status == "paid" and state in (OrderState.PAID, OrderState.DELIVERED):
                # 新 event_id 落到已支付订单：重复支付忽略（不视为 ILLEGAL，避免回调重试风暴）
                self.audit.record(
                    actor="payment_webhook", role="service", action="payment.duplicate", resource="order",
                    resource_id=order_no, request_id=request_id, before={"state": state.value},
                    after={"state": state.value, "event_id": event_id, "reason": "new_event_on_paid"},
                )
                return {"ok": True, "event_id": event_id, "order_no": order_no, "state": state.value,
                        "status": "duplicate_payment_ignored", "fulfilled": False}
            with self.store.transaction():
                # 第 3 层：状态机
                new_state = self._apply_event(
                    order, event, actor="payment_webhook", role="service", action="payment.applied",
                    request_id=request_id, now_iso=now_iso,
                )
                fulfilled = False
                if status == "paid" and new_state == OrderState.PAID:
                    order2 = self.store.get_order(order_no)
                    assert order2 is not None
                    new_state = self._apply_event(
                        order2, OrderEvent.FULFILL, actor="system", role="service", action="fulfill.done",
                        request_id=request_id, now_iso=now_iso,
                    )
                    # 第 4 层：仅当无有效令牌才生成（明文只出现在首次响应里，不落库）
                    plain = issue_token_if_absent(
                        self.store, order_no, now_epoch=now, ttl_h=self.token_ttl_h, max_downloads=self.max_downloads
                    )
                    if plain:
                        issued["plain"] = plain
                        self.audit.record(
                            actor="system", role="service", action="token.issued", resource="order",
                            resource_id=order_no, request_id=request_id,
                            after={"token_hash8": hash_token(plain)[:8]},
                        )
                    fulfilled = True
                return {"ok": True, "event_id": event_id, "order_no": order_no, "state": new_state.value,
                        "status": "applied", "fulfilled": fulfilled}

        result, executed = self.idem.run_once(f"pay:{event_id}", handler)
        resp = dict(result)
        resp["duplicate"] = not executed
        if not executed:
            # 重放：不执行 handler，fulfilled 只在首次为 true（ADR-0006 §2）
            resp["fulfilled"] = False
            self.audit.record(
                actor="payment_webhook", role="service", action="payment.duplicate", resource="order",
                resource_id=order_no, request_id=request_id,
                after={"event_id": event_id, "reason": "idempotent_replay"},
            )
        if executed and "plain" in issued:
            resp["download_token"] = issued["plain"]
            resp["download_url"] = f"/store/download/{issued['plain']}"
        return resp

    # ---------------- 管理操作 ----------------
    def admin_confirm(self, order_no: str, actor: str, role: str, request_id: str = "") -> dict:
        """ADMIN_MARK_PAID → PAID，随后 FULFILL → DELIVERED 并签发下载令牌（手动确认即交付）。"""
        now = self.now()
        now_iso = iso_from_epoch(now)
        plain: str | None = None
        with self.store.transaction():
            order = self.store.get_order(order_no)
            if order is None:
                raise OrderNotFoundError(f"订单 {order_no} 不存在", order_no=order_no)
            before = OrderState(order["state"])
            new_state = self._apply_event(
                order, OrderEvent.ADMIN_MARK_PAID, actor=actor, role=role, action="admin.confirm",
                request_id=request_id, now_iso=now_iso,
            )
            if new_state == OrderState.PAID:
                order2 = self.store.get_order(order_no)
                assert order2 is not None
                new_state = self._apply_event(
                    order2, OrderEvent.FULFILL, actor=actor, role=role, action="fulfill.done",
                    request_id=request_id, now_iso=now_iso,
                )
                plain = issue_token_if_absent(
                    self.store, order_no, now_epoch=now, ttl_h=self.token_ttl_h, max_downloads=self.max_downloads
                )
                if plain:
                    self.audit.record(
                        actor=actor, role=role, action="token.issued", resource="order", resource_id=order_no,
                        request_id=request_id, after={"token_hash8": hash_token(plain)[:8]},
                    )
        out = {"order_no": order_no, "state": new_state.value, "previous_state": before.value}
        if plain:
            out["download_token"] = plain
            out["download_url"] = f"/store/download/{plain}"
        return out

    def admin_refund(self, order_no: str, actor: str, role: str, request_id: str = "") -> dict:
        """ADMIN_REFUND → REFUNDED，并自动撤销该订单全部下载令牌。"""
        now = self.now()
        now_iso = iso_from_epoch(now)
        revoked = 0
        with self.store.transaction():
            order = self.store.get_order(order_no)
            if order is None:
                raise OrderNotFoundError(f"订单 {order_no} 不存在", order_no=order_no)
            before = OrderState(order["state"])
            new_state = self._apply_event(
                order, OrderEvent.ADMIN_REFUND, actor=actor, role=role, action="admin.refund",
                request_id=request_id, now_iso=now_iso,
            )
            if new_state == OrderState.REFUNDED:
                revoked = revoke_tokens_for_order(self.store, order_no, now_epoch=now)
                if revoked:
                    self.audit.record(
                        actor=actor, role=role, action="token.revoked", resource="order", resource_id=order_no,
                        request_id=request_id, after={"revoked": revoked},
                    )
        return {"order_no": order_no, "state": new_state.value, "previous_state": before.value, "revoked_tokens": revoked}

    # ---------------- 退款申请 / 取消 / 过期（供测试与后续端点用） ----------------
    def request_refund(self, order_no: str, actor: str, role: str, request_id: str = "") -> dict:
        now_iso = iso_from_epoch(self.now())
        with self.store.transaction():
            order = self.store.get_order(order_no)
            if order is None:
                raise OrderNotFoundError(f"订单 {order_no} 不存在", order_no=order_no)
            before = OrderState(order["state"])
            new_state = self._apply_event(
                order, OrderEvent.REFUND_REQUEST, actor=actor, role=role, action="order.status_changed",
                request_id=request_id, now_iso=now_iso,
            )
        return {"order_no": order_no, "state": new_state.value, "previous_state": before.value}

    def resolve_refund(self, order_no: str, *, approve: bool, actor: str, role: str, request_id: str = "") -> dict:
        now = self.now()
        now_iso = iso_from_epoch(now)
        event = OrderEvent.REFUND_APPROVED if approve else OrderEvent.REFUND_REJECTED
        action = "refund.approved" if approve else "refund.rejected"
        revoked = 0
        with self.store.transaction():
            order = self.store.get_order(order_no)
            if order is None:
                raise OrderNotFoundError(f"订单 {order_no} 不存在", order_no=order_no)
            before = OrderState(order["state"])
            new_state = self._apply_event(
                order, event, actor=actor, role=role, action=action, request_id=request_id, now_iso=now_iso
            )
            if approve and new_state == OrderState.REFUNDED:
                revoked = revoke_tokens_for_order(self.store, order_no, now_epoch=now)
                if revoked:
                    self.audit.record(
                        actor=actor, role=role, action="token.revoked", resource="order", resource_id=order_no,
                        request_id=request_id, after={"revoked": revoked},
                    )
        return {"order_no": order_no, "state": new_state.value, "previous_state": before.value, "revoked_tokens": revoked}

    def cancel_order(
        self, order_no: str, actor: str, role: str, request_id: str = "", *, event: OrderEvent = OrderEvent.CANCEL
    ) -> dict:
        now_iso = iso_from_epoch(self.now())
        with self.store.transaction():
            order = self.store.get_order(order_no)
            if order is None:
                raise OrderNotFoundError(f"订单 {order_no} 不存在", order_no=order_no)
            before = OrderState(order["state"])
            new_state = self._apply_event(
                order, event, actor=actor, role=role, action="order.status_changed",
                request_id=request_id, now_iso=now_iso,
            )
        return {"order_no": order_no, "state": new_state.value, "previous_state": before.value}
