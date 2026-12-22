"""Unit tests for the Telegram bot's security boundaries (no network or database)."""

from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

BOT_PATH = Path(__file__).resolve().parents[1] / "bot.py"
SPEC = importlib.util.spec_from_file_location("omnibook_bot", BOT_PATH)
assert SPEC and SPEC.loader
bot_module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bot_module)


class FakeEngine:
    def __init__(self) -> None:
        self.customers = [{"id": 5, "membership_code": "BOT-001"}]
        self.phones = [{"customer_id": 5, "phone_number": "09120000000"}]
        self.appointments = {"id": 10, "customer_id": 5, "status": "CONFIRMED"}
        self.calls: list[tuple[str, str, dict | None]] = []
        self.next_id = 6

    def list_all(self, resource: str, limit: int = 100) -> list[dict]:
        if resource == "customers":
            return list(self.customers)
        if resource == "customer-phones":
            return list(self.phones)
        if resource == "appointments":
            return [self.appointments]
        if resource == "services":
            return []
        if resource == "resource-services":
            return []
        return []

    def call(self, method: str, path: str, payload: dict | None = None):
        self.calls.append((method, path, payload))
        if method == "POST" and path == "/v1/customers":
            created = {"id": self.next_id, **payload}
            self.next_id += 1
            self.customers.append(created)
            return created
        if method == "POST" and path == "/v1/customer-phones":
            self.phones.append(dict(payload or {}))
            return dict(payload or {})
        if method == "GET" and path.startswith("/v1/appointments/"):
            return dict(self.appointments)
        if method == "GET" and path.endswith("/events?limit=100"):
            return []
        raise AssertionError(f"Unexpected engine call: {method} {path}")

    def availability(self, pair_id: int, day, step_minutes: int = 30) -> list[str]:
        return []


class FakeTelegram:
    def __init__(self) -> None:
        self.messages: list[tuple[int, str, dict | None]] = []
        self.callback_answers: list[tuple[str, str]] = []
        self.markup_edits: list[tuple[int, int]] = []

    def send_message(self, chat_id: int, text: str, reply_markup: dict | None = None) -> None:
        self.messages.append((chat_id, text, reply_markup))

    def edit_reply_markup(self, chat_id: int, message_id: int) -> None:
        self.markup_edits.append((chat_id, message_id))

    def answer_callback(self, callback_id: str, text: str = "") -> None:
        self.callback_answers.append((callback_id, text))


def make_bot(**kwargs) -> tuple[bot_module.Bot, FakeEngine, FakeTelegram]:
    engine = FakeEngine()
    telegram = FakeTelegram()
    bot = bot_module.Bot(
        engine=engine,
        telegram=telegram,
        tenant_id=1,
        timezone_name="Asia/Tehran",
        **kwargs,
    )
    return bot, engine, telegram


class BotSecurityTests(unittest.TestCase):
    def test_normalize_digits_and_escape(self) -> None:
        self.assertEqual(bot_module.normalize_digits("۰۹۱۲"), "0912")
        self.assertEqual(bot_module.escape("<tag>&"), "&lt;tag&gt;&amp;")

    def test_rejects_non_private_chat(self) -> None:
        bot, engine, telegram = make_bot()
        bot.on_message(
            {"chat": {"id": -1001, "type": "group"}, "text": "/services"}
        )
        self.assertEqual(len(telegram.messages), 1)
        self.assertIn("خصوصی", telegram.messages[0][1])
        self.assertEqual(engine.calls, [])

    def test_allowlist_blocks_unlisted_user(self) -> None:
        bot, _, telegram = make_bot(allowed_user_ids={111})
        bot.on_message({"chat": {"id": 222, "type": "private"}, "text": "/start"})
        self.assertEqual(len(telegram.messages), 1)
        self.assertIn("دسترسی", telegram.messages[0][1])

    def test_rate_limit_blocks_flood(self) -> None:
        bot, _, telegram = make_bot(rate_limit_requests=2, rate_limit_window=60.0)
        for _ in range(3):
            bot.on_message({"chat": {"id": 42, "type": "private"}, "text": "/help"})
        self.assertEqual(len(telegram.messages), 3)
        self.assertIn("تعداد درخواست‌ها زیاد است", telegram.messages[-1][1])

    def test_customer_isolation_does_not_attach_by_phone(self) -> None:
        bot, engine, _ = make_bot()
        customer_id = bot.find_or_create_customer(42, "سارا محمدی", "09120000000")
        self.assertEqual(customer_id, 6)
        self.assertEqual(bot.chat_customer_ids(42), [6])
        self.assertNotIn(5, bot.chat_customer_ids(42))
        created = next(item for item in engine.customers if item["id"] == 6)
        self.assertEqual(created["membership_code"], "TG-CHAT-42")
        phone = engine.phones[-1]
        self.assertEqual(phone["customer_id"], 6)
        self.assertEqual(bot.find_or_create_customer(42, "سارا محمدی", "09120000000"), 6)

    def test_chat_cannot_view_or_cancel_another_customers_appointment(self) -> None:
        bot, engine, telegram = make_bot()
        bot.show_history(42, 10)
        self.assertIn("قابل نمایش نیست", telegram.messages[-1][1])
        bot.cancel_appointment(42, 10, None)
        self.assertIn("متعلق به این گفتگو نیست", telegram.messages[-1][1])
        self.assertFalse(
            any(
                method == "POST" and path.endswith("/status")
                for method, path, _ in engine.calls
            )
        )

    def test_callback_in_group_is_rejected(self) -> None:
        bot, engine, telegram = make_bot()
        bot.on_callback(
            {
                "id": "cb1",
                "data": "m|services",
                "message": {"chat": {"id": -1001, "type": "group"}},
            }
        )
        self.assertEqual(telegram.callback_answers[0][0], "cb1")
        self.assertIn("خصوصی", telegram.callback_answers[0][1])
        self.assertEqual(engine.calls, [])

    def test_expired_booking_state_is_discarded(self) -> None:
        bot, _, _ = make_bot()
        bot_module.CHAT_STATE[7] = {"mode": "awaiting_date", "updated_at": 0.0}
        self.assertIsNone(bot._get_state(7))
        self.assertNotIn(7, bot_module.CHAT_STATE)


if __name__ == "__main__":
    unittest.main()
