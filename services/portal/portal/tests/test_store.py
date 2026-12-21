"""PT-02 交易核心单测：状态机矩阵（77 格全覆盖）、回调验签/幂等重放、下载令牌、HTTP 全流程。"""
from __future__ import annotations

import json
import unittest
from pathlib import Path

from fastapi.testclient import TestClient
from hermes_platform.audit import AuditLog
from hermes_platform.idempotency import IdempotencyStore
from portal.app import create_app
from portal.store.downloads import (
    TokenExpiredError,
    TokenLimitError,
    TokenNotFoundError,
    TokenRevokedError,
    consume_download,
    hash_token,
    issue_token_if_absent,
    revoke_tokens_for_order,
    validate_token,
)
from portal.store.models import SAMPLE_FILE, PortalStore, iso_from_epoch
from portal.store.payments import (
    InvalidPaymentParamsError,
    InvalidSignatureError,
    OrderNotFoundError,
    PaymentService,
    ProductNotFoundError,
    StaleTimestampError,
    sign_payload,
)
from portal.store.state_machine import (
    TRANSITIONS,
    IllegalTransitionError,
    OrderEvent,
    OrderState,
    transition,
)

E = OrderEvent
S = OrderState
ALL_STATES = list(S)
ALL_EVENTS = list(E)
TERMINAL = (S.REFUNDED, S.CANCELLED, S.EXPIRED)

# ADR-0006 §1 矩阵的合法格（不含 REFUND_REJECTED，它单独测）
LEGAL = {
    (None, E.ORDER_CREATE): S.PENDING_PAYMENT,
    (S.PENDING_PAYMENT, E.PAYMENT_CONFIRMED): S.PAID,
    (S.PENDING_PAYMENT, E.PAYMENT_FAILED): S.CANCELLED,
    (S.PENDING_PAYMENT, E.CANCEL): S.CANCELLED,
    (S.PENDING_PAYMENT, E.EXPIRE): S.EXPIRED,
    (S.PENDING_PAYMENT, E.ADMIN_MARK_PAID): S.PAID,
    (S.PAID, E.FULFILL): S.DELIVERED,
    (S.PAID, E.REFUND_REQUEST): S.REFUND_REQUESTED,
    (S.PAID, E.ADMIN_REFUND): S.REFUNDED,
    (S.DELIVERED, E.REFUND_REQUEST): S.REFUND_REQUESTED,
    (S.DELIVERED, E.ADMIN_REFUND): S.REFUNDED,
    (S.REFUND_REQUESTED, E.REFUND_APPROVED): S.REFUNDED,
    (S.REFUND_REQUESTED, E.ADMIN_REFUND): S.REFUNDED,
}


class FakeClock:
    def __init__(self, start: float = 1_800_000_000.0):
        self.t = float(start)

    def __call__(self) -> float:
        return self.t

    def advance(self, seconds: float) -> None:
        self.t += seconds


class StateMachineTest(unittest.TestCase):
    def test_enums(self):
        self.assertEqual(len(ALL_STATES), 7)
        self.assertEqual(len(ALL_EVENTS), 11)
        self.assertEqual(len(TRANSITIONS), 12)

    def test_full_matrix_77_cells(self):
        checked = 0
        for current in [None, *ALL_STATES]:
            for event in ALL_EVENTS:
                if event == E.REFUND_REJECTED:
                    continue
                checked += 1
                expected = LEGAL.get((current, event))
                if expected is not None:
                    self.assertEqual(transition(current, event), expected, (current, event))
                else:
                    with self.assertRaises(IllegalTransitionError, msg=f"{current} + {event} 应非法"):
                        transition(current, event)
        self.assertEqual(checked, 8 * 10)  # （无订单 + 7 状态）×（11 事件 − REFUND_REJECTED）

    def test_refund_rejected_returns_to_previous_state(self):
        for back in (S.PAID, S.DELIVERED):
            self.assertEqual(transition(S.REFUND_REQUESTED, E.REFUND_REJECTED, refund_from_state=back), back)
        for bad in (None, S.PENDING_PAYMENT, S.REFUND_REQUESTED, "BOGUS"):
            with self.assertRaises(IllegalTransitionError):
                transition(S.REFUND_REQUESTED, E.REFUND_REJECTED, refund_from_state=bad)
        with self.assertRaises(IllegalTransitionError):
            transition(S.PAID, E.REFUND_REJECTED, refund_from_state=S.PAID)

    def test_delivered_cannot_go_back_to_pending(self):
        with self.assertRaises(IllegalTransitionError) as ctx:
            transition(S.DELIVERED, E.ORDER_CREATE, order_no="ORD-1")
        self.assertEqual(ctx.exception.code, "ILLEGAL_TRANSITION")
        self.assertEqual(ctx.exception.http_status, 409)
        self.assertEqual(ctx.exception.details["state"], "DELIVERED")

    def test_terminal_states_reject_every_event(self):
        for st in TERMINAL:
            for ev in ALL_EVENTS:
                with self.assertRaises(IllegalTransitionError, msg=f"{st} + {ev}"):
                    transition(st, ev, refund_from_state=S.DELIVERED)

    def test_no_order_only_order_create(self):
        for ev in ALL_EVENTS:
            if ev == E.ORDER_CREATE:
                self.assertEqual(transition(None, ev), S.PENDING_PAYMENT)
            else:
                with self.assertRaises(IllegalTransitionError):
                    transition(None, ev)


class StoreServiceBase(unittest.TestCase):
    SECRET = "test_pay_secret"

    def setUp(self):
        self.clock = FakeClock()
        self.store = PortalStore(":memory:")
        self.store.seed_default_products()
        self.audit = AuditLog(":memory:")
        self.idem = IdempotencyStore(":memory:")
        self.svc = PaymentService(self.store, self.audit, self.idem, secret=self.SECRET, now_epoch=self.clock)

    def new_order(self, user="alice", product="demo-1") -> dict:
        return self.svc.create_order(user, "user", product)

    def paid_payload(self, order_no: str, event_id: str = "evt_1", amount: int = 9900, status: str = "paid") -> dict:
        return {"event_id": event_id, "order_no": order_no, "amount_cents": amount, "status": status, "paid_at": "2026-12-20T00:00:00Z"}

    def signed(self, payload: dict, *, ts: int | None = None, secret: str | None = None) -> tuple[bytes, str, str]:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        ts_s = str(int(self.clock()) if ts is None else ts)
        return body, ts_s, sign_payload(secret or self.SECRET, ts_s, body)

    def webhook(self, payload: dict, **kw) -> dict:
        body, ts, sig = self.signed(payload, **kw)
        return self.svc.handle_webhook(body, ts, sig, request_id="req-test")

    def audits(self, action: str) -> list[dict]:
        return self.audit.query(action=action, limit=500)

    def paid_order(self, order_no: str | None = None, event_id: str = "evt_pay_1") -> tuple[str, dict]:
        if order_no is None:
            order_no = self.new_order()["order_no"]
        return order_no, self.webhook(self.paid_payload(order_no, event_id))


class PaymentServiceTest(StoreServiceBase):
    def test_create_order(self):
        o1 = self.new_order()
        self.assertRegex(o1["order_no"], r"^ORD-\d{8}-0001$")
        self.assertEqual(o1["state"], "PENDING_PAYMENT")
        self.assertEqual(o1["amount_cents"], 9900)
        self.assertTrue(o1["pay_url"].startswith("/store/mock-pay/"))
        o2 = self.new_order()
        self.assertTrue(o2["order_no"].endswith("-0002"))
        self.assertEqual(self.store.count("orders"), 2)
        self.assertEqual(len(self.audits("order.created")), 2)
        self.assertEqual(self.store.get_order(o1["order_no"])["user_id"], "alice")

    def test_create_order_invalid_inputs(self):
        with self.assertRaises(ProductNotFoundError) as ctx:
            self.svc.create_order("alice", "user", "nope")
        self.assertEqual(ctx.exception.http_status, 404)
        with self.assertRaises(InvalidPaymentParamsError):
            self.svc.create_order("alice", "user", "")
        with self.assertRaises(InvalidPaymentParamsError):
            self.svc.create_order("alice", "user", None)
        self.store.add_product("off-1", "下架商品", 100, str(SAMPLE_FILE), active=False)
        with self.assertRaises(ProductNotFoundError):
            self.svc.create_order("alice", "user", "off-1")

    def test_webhook_replay_three_times(self):
        order_no = self.new_order()["order_no"]
        payload = self.paid_payload(order_no, "evt_replay_1")
        r1 = self.webhook(payload)
        self.assertTrue(r1["fulfilled"])
        self.assertEqual(r1["state"], "DELIVERED")
        self.assertFalse(r1["duplicate"])
        self.assertIn("download_token", r1)
        self.assertEqual(r1["download_url"], f"/store/download/{r1['download_token']}")

        r2 = self.webhook(payload)
        r3 = self.webhook(payload)
        for r in (r2, r3):
            self.assertFalse(r["fulfilled"])
            self.assertTrue(r["duplicate"])
            self.assertEqual(r["state"], "DELIVERED")
            self.assertNotIn("download_token", r)

        self.assertEqual(self.store.count("payment_events"), 1)
        self.assertEqual(self.store.count_payment_events("evt_replay_1"), 1)
        self.assertEqual(self.store.count("download_tokens"), 1)
        self.assertTrue(self.idem.seen("pay:evt_replay_1"))
        self.assertEqual(self.store.get_order(order_no)["state"], "DELIVERED")

        # 审计：3 条回调事件记录（payment.received ×3），但发货只有 1 次；重复 2 次
        self.assertEqual(len(self.audits("order.created")), 1)
        self.assertEqual(len(self.audits("payment.received")), 3)
        self.assertEqual(len(self.audits("payment.applied")), 1)
        self.assertEqual(len(self.audits("fulfill.done")), 1)
        self.assertEqual(len(self.audits("token.issued")), 1)
        self.assertEqual(len(self.audits("payment.duplicate")), 2)
        applied = self.audits("payment.applied")[0]
        self.assertEqual((applied["before"]["state"], applied["after"]["state"]), ("PENDING_PAYMENT", "PAID"))
        fulfill = self.audits("fulfill.done")[0]
        self.assertEqual((fulfill["before"]["state"], fulfill["after"]["state"]), ("PAID", "DELIVERED"))

    def test_invalid_signature_401(self):
        order_no = self.new_order()["order_no"]
        body, ts, _ = self.signed(self.paid_payload(order_no))
        with self.assertRaises(InvalidSignatureError) as ctx:
            self.svc.handle_webhook(body, ts, "deadbeef" * 8)
        self.assertEqual((ctx.exception.code, ctx.exception.http_status), ("INVALID_SIGNATURE", 401))
        with self.assertRaises(InvalidSignatureError):
            self.svc.handle_webhook(body, ts, None)
        with self.assertRaises(InvalidSignatureError):
            self.svc.handle_webhook(body, None, "x")
        self.assertEqual(self.store.count("payment_events"), 0)
        self.assertEqual(self.store.get_order(order_no)["state"], "PENDING_PAYMENT")
        self.assertEqual(len(self.audits("payment.received")), 0)

    def test_stale_timestamp_400(self):
        order_no = self.new_order()["order_no"]
        for offset in (-301, 301):
            body, ts, sig = self.signed(self.paid_payload(order_no, f"evt_stale_{offset}"), ts=int(self.clock()) + offset)
            with self.assertRaises(StaleTimestampError) as ctx:
                self.svc.handle_webhook(body, ts, sig)
            self.assertEqual((ctx.exception.code, ctx.exception.http_status), ("STALE_TIMESTAMP", 400))
        body, ts, sig = self.signed(self.paid_payload(order_no, "evt_ok_ts"), ts=int(self.clock()) - 299)
        self.assertEqual(self.svc.handle_webhook(body, ts, sig)["state"], "DELIVERED")

    def test_amount_mismatch_422_then_retry_ok(self):
        order_no = self.new_order()["order_no"]
        bad = self.paid_payload(order_no, "evt_amount", amount=1)
        with self.assertRaises(InvalidPaymentParamsError) as ctx:
            self.webhook(bad)
        self.assertEqual(ctx.exception.http_status, 422)
        self.assertEqual(self.store.get_order(order_no)["state"], "PENDING_PAYMENT")
        self.assertFalse(self.idem.seen("pay:evt_amount"))
        ok = self.webhook(self.paid_payload(order_no, "evt_amount", amount=9900))
        self.assertTrue(ok["fulfilled"])

    def test_invalid_payload_shape_422(self):
        order_no = self.new_order()["order_no"]
        for bad in (
            {"order_no": order_no, "amount_cents": 9900, "status": "paid"},         # 缺 event_id
            {"event_id": "e1", "amount_cents": 9900, "status": "paid"},              # 缺 order_no
            {"event_id": "e2", "order_no": order_no, "amount_cents": 9900, "status": "pending"},
            {"event_id": "e3", "order_no": order_no, "amount_cents": "9900", "status": "paid"},
            {"event_id": "e4", "order_no": order_no, "amount_cents": True, "status": "paid"},
            {"event_id": "e5", "order_no": order_no, "amount_cents": -1, "status": "paid"},
        ):
            with self.assertRaises(InvalidPaymentParamsError, msg=str(bad)):
                self.webhook(bad)
        body = b"not-json"
        ts = str(int(self.clock()))
        with self.assertRaises(InvalidPaymentParamsError):
            self.svc.handle_webhook(body, ts, sign_payload(self.SECRET, ts, body))
        self.assertEqual(self.store.count("payment_events"), 0)

    def test_failed_payment_cancels_order(self):
        order_no = self.new_order()["order_no"]
        r = self.webhook(self.paid_payload(order_no, "evt_fail", status="failed"))
        self.assertEqual(r["state"], "CANCELLED")
        self.assertFalse(r["fulfilled"])
        self.assertEqual(self.store.count("download_tokens"), 0)

    def test_late_payment_on_cancelled_409_with_audit(self):
        order_no = self.new_order()["order_no"]
        self.svc.cancel_order(order_no, "alice", "user")
        self.assertEqual(self.store.get_order(order_no)["state"], "CANCELLED")
        with self.assertRaises(IllegalTransitionError) as ctx:
            self.webhook(self.paid_payload(order_no, "evt_late"))
        self.assertEqual((ctx.exception.code, ctx.exception.http_status), ("ILLEGAL_TRANSITION", 409))
        self.assertEqual(self.store.get_order(order_no)["state"], "CANCELLED")
        self.assertEqual(len(self.audits("payment.late_on_closed")), 1)
        self.assertEqual(self.store.count("download_tokens"), 0)
        self.assertFalse(self.idem.seen("pay:evt_late"))

    def test_expired_order_paid_is_late_409(self):
        order_no = self.new_order()["order_no"]
        self.svc.cancel_order(order_no, "system", "service", event=E.EXPIRE)
        self.assertEqual(self.store.get_order(order_no)["state"], "EXPIRED")
        with self.assertRaises(IllegalTransitionError):
            self.webhook(self.paid_payload(order_no, "evt_late_exp"))
        self.assertEqual(len(self.audits("payment.late_on_closed")), 1)

    def test_new_event_on_paid_order_duplicate_ignored(self):
        order_no, r1 = self.paid_order(event_id="evt_a")
        r2 = self.webhook(self.paid_payload(order_no, "evt_b"))
        self.assertEqual(r2["status"], "duplicate_payment_ignored")
        self.assertFalse(r2["fulfilled"])
        self.assertEqual(r2["state"], "DELIVERED")
        self.assertEqual(self.store.get_order(order_no)["state"], "DELIVERED")
        self.assertEqual(self.store.count("download_tokens"), 1)
        self.assertEqual(self.store.count("payment_events"), 2)
        self.assertEqual(len(self.audits("payment.duplicate")), 1)
        self.assertEqual(len(self.audits("fulfill.done")), 1)

    def test_unknown_order_404_and_no_idempotency_key(self):
        with self.assertRaises(OrderNotFoundError) as ctx:
            self.webhook(self.paid_payload("ORD-20990101-0001", "evt_unknown"))
        self.assertEqual(ctx.exception.http_status, 404)
        self.assertFalse(self.idem.seen("pay:evt_unknown"))
        self.assertEqual(self.store.count("download_tokens"), 0)

    def test_get_order_for_owner_rules(self):
        order_no = self.new_order()["order_no"]
        self.assertEqual(self.svc.get_order_for(order_no, "alice", "user")["order_no"], order_no)
        self.assertEqual(self.svc.get_order_for(order_no, "admin", "admin")["order_no"], order_no)
        with self.assertRaises(Exception) as ctx:
            self.svc.get_order_for(order_no, "bob", "user")
        self.assertEqual(ctx.exception.code, "FORBIDDEN")
        with self.assertRaises(OrderNotFoundError):
            self.svc.get_order_for("ORD-NOPE", "alice", "user")


class RefundAndAdminFlowTest(StoreServiceBase):
    def test_admin_refund_revokes_tokens(self):
        order_no, paid = self.paid_order()
        token = paid["download_token"]
        res = self.svc.admin_refund(order_no, "admin", "admin", request_id="req-r")
        self.assertEqual(res["state"], "REFUNDED")
        self.assertEqual(res["previous_state"], "DELIVERED")
        self.assertEqual(res["revoked_tokens"], 1)
        with self.assertRaises(TokenRevokedError) as ctx:
            validate_token(self.store, token, now_epoch=self.clock())
        self.assertEqual((ctx.exception.code, ctx.exception.http_status), ("TOKEN_REVOKED", 410))
        refund_audit = self.audits("admin.refund")[0]
        self.assertEqual((refund_audit["before"]["state"], refund_audit["after"]["state"]), ("DELIVERED", "REFUNDED"))
        self.assertEqual(refund_audit["actor"], "admin")
        self.assertEqual(len(self.audits("token.revoked")), 1)
        self.assertIsNotNone(self.store.conn.execute("SELECT revoked_at FROM download_tokens").fetchone()[0])

    def test_admin_refund_illegal_on_pending_409(self):
        order_no = self.new_order()["order_no"]
        with self.assertRaises(IllegalTransitionError) as ctx:
            self.svc.admin_refund(order_no, "admin", "admin")
        self.assertEqual(ctx.exception.http_status, 409)
        self.assertEqual(self.store.get_order(order_no)["state"], "PENDING_PAYMENT")
        illegal = self.audits("order.transition_illegal")
        self.assertEqual(len(illegal), 1)
        self.assertEqual(illegal[0]["action"], "order.transition_illegal")

    def test_request_refund_rejected_returns_to_delivered(self):
        order_no, paid = self.paid_order()
        token = paid["download_token"]
        r1 = self.svc.request_refund(order_no, "alice", "user")
        self.assertEqual(r1["state"], "REFUND_REQUESTED")
        order = self.store.get_order(order_no)
        self.assertEqual(order["refund_from_state"], "DELIVERED")
        r2 = self.svc.resolve_refund(order_no, approve=False, actor="admin", role="admin")
        self.assertEqual(r2["state"], "DELIVERED")
        self.assertIsNone(self.store.get_order(order_no)["refund_from_state"])
        self.assertEqual(validate_token(self.store, token, now_epoch=self.clock())["order_no"], order_no)  # 令牌仍有效
        self.assertEqual(len(self.audits("refund.rejected")), 1)

    def test_request_refund_approved_refunds_and_revokes(self):
        order_no, paid = self.paid_order()
        self.svc.request_refund(order_no, "alice", "user")
        r = self.svc.resolve_refund(order_no, approve=True, actor="admin", role="admin")
        self.assertEqual(r["state"], "REFUNDED")
        self.assertEqual(r["revoked_tokens"], 1)
        with self.assertRaises(TokenRevokedError):
            validate_token(self.store, paid["download_token"], now_epoch=self.clock())
        self.assertEqual(len(self.audits("refund.approved")), 1)
        self.assertEqual(len(self.audits("token.revoked")), 1)

    def test_admin_confirm_marks_paid_and_delivers(self):
        order_no = self.new_order()["order_no"]
        res = self.svc.admin_confirm(order_no, "admin", "admin", request_id="req-c")
        self.assertEqual(res["state"], "DELIVERED")
        self.assertEqual(res["previous_state"], "PENDING_PAYMENT")
        self.assertIn("download_token", res)
        self.assertIsNotNone(self.store.get_order(order_no)["paid_at"])
        self.assertIsNotNone(self.store.get_order(order_no)["delivered_at"])
        self.assertEqual(len(self.audits("admin.confirm")), 1)
        self.assertEqual(len(self.audits("fulfill.done")), 1)
        self.assertEqual(self.store.count("download_tokens"), 1)
        with self.assertRaises(IllegalTransitionError):
            self.svc.admin_confirm(order_no, "admin", "admin")  # 已 DELIVERED 不能再确认

    def test_cancel_and_terminal_rejects(self):
        order_no = self.new_order()["order_no"]
        r = self.svc.cancel_order(order_no, "alice", "user")
        self.assertEqual(r["state"], "CANCELLED")
        with self.assertRaises(IllegalTransitionError):
            self.svc.cancel_order(order_no, "alice", "user")
        with self.assertRaises(IllegalTransitionError):
            self.svc.admin_refund(order_no, "admin", "admin")


class DownloadTokenTest(unittest.TestCase):
    def setUp(self):
        self.clock = FakeClock()
        self.store = PortalStore(":memory:")
        self.store.seed_default_products()
        self.order_no = "ORD-20270115-0001"
        self.store.conn.execute(
            "INSERT INTO orders (order_no, user_id, product_id, amount_cents, state, created_at, updated_at)"
            " VALUES (?,?,?,?, 'DELIVERED', '2027-01-15T00:00:00+00:00', '2027-01-15T00:00:00+00:00')",
            (self.order_no, "alice", "demo-1", 9900),
        )
        self.store.conn.commit()

    def test_token_hash_only_stored(self):
        plain = issue_token_if_absent(self.store, self.order_no, now_epoch=self.clock())
        self.assertIsNotNone(plain)
        self.assertGreaterEqual(len(plain), 40)
        row = self.store.conn.execute("SELECT * FROM download_tokens").fetchone()
        self.assertEqual(row["token_hash"], hash_token(plain))
        self.assertEqual(len(row["token_hash"]), 64)
        self.assertNotEqual(row["token_hash"], plain)
        self.assertEqual(row["max_downloads"], 5)
        self.assertEqual(row["downloads_count"], 0)
        self.assertEqual(row["expires_at"], iso_from_epoch(self.clock() + 72 * 3600))
        self.assertIsNone(row["revoked_at"])
        # 表里任何列都不应出现明文
        self.assertNotIn(plain, " ".join(str(v) for v in tuple(row)))

    def test_issue_only_once_while_valid(self):
        plain = issue_token_if_absent(self.store, self.order_no, now_epoch=self.clock())
        self.assertIsNotNone(plain)
        self.assertIsNone(issue_token_if_absent(self.store, self.order_no, now_epoch=self.clock()))
        self.assertEqual(self.store.count("download_tokens"), 1)

    def test_consume_up_to_max_then_429(self):
        plain = issue_token_if_absent(self.store, self.order_no, now_epoch=self.clock())
        for i in range(1, 6):
            row = consume_download(self.store, plain, now_epoch=self.clock())
            self.assertEqual(row["downloads_count"], i)
        with self.assertRaises(TokenLimitError) as ctx:
            consume_download(self.store, plain, now_epoch=self.clock())
        self.assertEqual((ctx.exception.code, ctx.exception.http_status), ("TOKEN_LIMIT", 429))

    def test_expired_token_410_and_new_issue_after_expiry(self):
        plain = issue_token_if_absent(self.store, self.order_no, now_epoch=self.clock())
        self.clock.advance(72 * 3600 + 1)
        with self.assertRaises(TokenExpiredError) as ctx:
            validate_token(self.store, plain, now_epoch=self.clock())
        self.assertEqual((ctx.exception.code, ctx.exception.http_status), ("TOKEN_EXPIRED", 410))
        fresh = issue_token_if_absent(self.store, self.order_no, now_epoch=self.clock())
        self.assertIsNotNone(fresh)
        self.assertNotEqual(fresh, plain)
        self.assertEqual(self.store.count("download_tokens"), 2)

    def test_revoked_token_410(self):
        plain = issue_token_if_absent(self.store, self.order_no, now_epoch=self.clock())
        n = revoke_tokens_for_order(self.store, self.order_no, now_epoch=self.clock())
        self.assertEqual(n, 1)
        self.assertEqual(revoke_tokens_for_order(self.store, self.order_no, now_epoch=self.clock()), 0)
        with self.assertRaises(TokenRevokedError) as ctx:
            validate_token(self.store, plain, now_epoch=self.clock())
        self.assertEqual(ctx.exception.code, "TOKEN_REVOKED")

    def test_unknown_token_404(self):
        with self.assertRaises(TokenNotFoundError) as ctx:
            validate_token(self.store, "not-a-real-token", now_epoch=self.clock())
        self.assertEqual((ctx.exception.code, ctx.exception.http_status), ("TOKEN_NOT_FOUND", 404))
        with self.assertRaises(TokenNotFoundError):
            validate_token(self.store, "", now_epoch=self.clock())


HTML = {"accept": "text/html"}
USERS = "admin:admin123:admin,user:user123:user,user2:user2123:user"


class HttpStoreFlowTest(unittest.TestCase):
    SECRET = "test_pay_secret"

    def setUp(self):
        self.clock = FakeClock()
        self.app = create_app(
            audit_db_path=":memory:",
            users_raw=USERS,
            session_secret="test-secret",
            pay_secret=self.SECRET,
            now_epoch=self.clock,
            store_db_path=":memory:",
            idem_db_path=":memory:",
        )
        self.client = TestClient(self.app, follow_redirects=False)
        self.audit: AuditLog = self.app.state.audit

    def login(self, name: str, pw: str):
        r = self.client.post("/login", data={"username": name, "password": pw, "next": "/dashboard"})
        self.assertEqual(r.status_code, 302)

    def logout(self):
        self.client.post("/logout")

    def signed_headers(self, payload: dict, *, ts: int | None = None, secret: str | None = None) -> tuple[bytes, dict]:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        ts_s = str(int(self.clock()) if ts is None else ts)
        sig = sign_payload(secret or self.SECRET, ts_s, body)
        return body, {"x-pay-timestamp": ts_s, "x-pay-signature": sig}

    def test_full_purchase_flow_http(self):
        self.login("user", "user123")
        r = self.client.post("/store/orders", json={"product_id": "demo-1"})
        self.assertEqual(r.status_code, 201)
        order = r.json()
        order_no = order["order_no"]
        self.assertEqual(order["state"], "PENDING_PAYMENT")

        payload = {"event_id": "evt_http_1", "order_no": order_no, "amount_cents": 9900, "status": "paid"}
        body, headers = self.signed_headers(payload)
        r1 = self.client.post("/store/payments/webhook", content=body, headers=headers)
        self.assertEqual(r1.status_code, 200)
        j1 = r1.json()
        self.assertTrue(j1["fulfilled"])
        token = j1["download_token"]
        self.assertTrue(token)

        for _ in range(2):
            rr = self.client.post("/store/payments/webhook", content=body, headers=headers)
            self.assertEqual(rr.status_code, 200)
            self.assertFalse(rr.json()["fulfilled"])
            self.assertNotIn("download_token", rr.json())
        self.assertEqual(self.app.state.store.count("download_tokens"), 1)
        self.assertEqual(self.app.state.store.count("payment_events"), 1)

        # 下载：流式返回商品文件 + 写审计
        d = self.client.get(f"/store/download/{token}")
        self.assertEqual(d.status_code, 200)
        self.assertEqual(d.content, Path(SAMPLE_FILE).read_bytes())
        self.assertIn("attachment", d.headers.get("content-disposition", ""))
        served = self.audit.query(action="download.served", limit=10)
        self.assertEqual(len(served), 1)
        self.assertEqual(served[0]["resource_id"], hash_token(token)[:8])
        self.assertNotIn(token, json.dumps(served))

        # 5 次后第 6 次 429 TOKEN_LIMIT
        for _ in range(4):
            self.assertEqual(self.client.get(f"/store/download/{token}").status_code, 200)
        lim = self.client.get(f"/store/download/{token}")
        self.assertEqual(lim.status_code, 429)
        self.assertEqual(lim.json()["code"], "TOKEN_LIMIT")

        # 订单详情：本人 200；他人 403；admin 200
        me = self.client.get(f"/store/orders/{order_no}")
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.json()["state"], "DELIVERED")
        self.logout()
        self.login("user2", "user2123")
        other = self.client.get(f"/store/orders/{order_no}")
        self.assertEqual(other.status_code, 403)
        self.assertEqual(other.json()["code"], "FORBIDDEN")
        self.logout()
        self.login("admin", "admin123")
        self.assertEqual(self.client.get(f"/store/orders/{order_no}").status_code, 200)
        page = self.client.get("/admin/orders", headers=HTML)
        self.assertEqual(page.status_code, 200)
        self.assertIn(order_no, page.text)
        self.assertIn("DELIVERED", page.text)

    def test_http_webhook_bad_signature_and_stale(self):
        self.login("user", "user123")
        order_no = self.client.post("/store/orders", json={"product_id": "demo-1"}).json()["order_no"]
        payload = {"event_id": "evt_bad", "order_no": order_no, "amount_cents": 9900, "status": "paid"}
        body, headers = self.signed_headers(payload, secret="wrong-secret")
        r = self.client.post("/store/payments/webhook", content=body, headers=headers)
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r.json()["code"], "INVALID_SIGNATURE")
        body, headers = self.signed_headers(payload, ts=int(self.clock()) - 1000)
        r2 = self.client.post("/store/payments/webhook", content=body, headers=headers)
        self.assertEqual(r2.status_code, 400)
        self.assertEqual(r2.json()["code"], "STALE_TIMESTAMP")
        self.assertEqual(self.app.state.store.get_order(order_no)["state"], "PENDING_PAYMENT")

    def test_http_admin_refund_revokes_and_download_410(self):
        self.login("user", "user123")
        order_no = self.client.post("/store/orders", json={"product_id": "demo-1"}).json()["order_no"]
        payload = {"event_id": "evt_refund", "order_no": order_no, "amount_cents": 9900, "status": "paid"}
        body, headers = self.signed_headers(payload)
        token = self.client.post("/store/payments/webhook", content=body, headers=headers).json()["download_token"]
        self.assertEqual(self.client.get(f"/store/download/{token}").status_code, 200)
        self.logout()
        self.login("admin", "admin123")
        r = self.client.post(f"/admin/orders/{order_no}/refund")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["state"], "REFUNDED")
        self.assertEqual(r.json()["revoked_tokens"], 1)
        d = self.client.get(f"/store/download/{token}")
        self.assertEqual(d.status_code, 410)
        self.assertEqual(d.json()["code"], "TOKEN_REVOKED")
        refund_audits = self.audit.query(action="admin.refund", limit=10)
        self.assertEqual(len(refund_audits), 1)
        self.assertEqual(refund_audits[0]["before"]["state"], "DELIVERED")
        self.assertEqual(refund_audits[0]["after"]["state"], "REFUNDED")

    def test_http_admin_confirm_manual(self):
        self.login("user", "user123")
        order_no = self.client.post("/store/orders", json={"product_id": "demo-2"}).json()["order_no"]
        self.logout()
        self.login("admin", "admin123")
        r = self.client.post(f"/admin/orders/{order_no}/confirm")
        self.assertEqual(r.status_code, 200)
        j = r.json()
        self.assertEqual(j["state"], "DELIVERED")
        self.assertIn("download_token", j)
        self.assertEqual(self.client.get(f"/store/download/{j['download_token']}").status_code, 200)
        again = self.client.post(f"/admin/orders/{order_no}/confirm")
        self.assertEqual(again.status_code, 409)
        self.assertEqual(again.json()["code"], "ILLEGAL_TRANSITION")

    def test_http_order_validation_errors(self):
        self.login("user", "user123")
        self.assertEqual(self.client.post("/store/orders", json={"product_id": "nope"}).status_code, 404)
        r = self.client.post("/store/orders", json={})
        self.assertEqual(r.status_code, 422)
        self.assertEqual(r.json()["code"], "INVALID_PARAMS")
        r2 = self.client.post("/store/orders", content=b"not json", headers={"content-type": "application/json"})
        self.assertEqual(r2.status_code, 422)

    def test_http_store_pages_render_products(self):
        self.assertEqual(self.client.get("/store").status_code, 200)
        page = self.client.get("/store", headers=HTML).text
        self.assertIn("demo-1", page)
        detail = self.client.get("/store/products/demo-1", headers=HTML).text
        self.assertIn("99.00", detail)
        self.assertEqual(self.client.get("/store/products/nope", headers=HTML).status_code, 200)

    def test_http_download_unknown_token_404(self):
        r = self.client.get("/store/download/unknown-token")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.json()["code"], "TOKEN_NOT_FOUND")


if __name__ == "__main__":
    unittest.main()
