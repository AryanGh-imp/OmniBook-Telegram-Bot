"""Long-polling Telegram bot for OmniBook Engine.

The bot is intentionally a thin HTTP client: it never imports the application
package and never touches PostgreSQL directly. All reads and writes go through
the Engine HTTP API, which keeps authentication, RLS, constraints and booking
history inside the existing backend.
"""

from __future__ import annotations

import html
import json
import os
import re
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import deque
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

STATUS_LABELS = {
    "PENDING": "در انتظار تأیید",
    "CONFIRMED": "تأیید شده",
    "COMPLETED": "انجام شده",
    "NO_SHOW": "حاضر نشده",
    "CANCELLED_BY_CUSTOMER": "لغو شده توسط مشتری",
    "CANCELLED_BY_PROVIDER": "لغو شده توسط ارائه‌دهنده",
}

ERROR_LABELS = {
    "Time is unavailable": "این زمان دیگر آزاد نیست؛ لطفاً زمان یا روز دیگری انتخاب کنید.",
    "Active booking limit reached": (
        "حداکثر تعداد نوبت‌های فعال برای این مشتری تکمیل شده است؛ "
        "ابتدا یکی از نوبت‌ها را لغو کنید."
    ),
    "New booking cannot start in the past": "زمان انتخاب‌شده در گذشته است.",
    "Booking target is inactive": "این سرویس یا تقویم رزرو غیرفعال است.",
    "Invalid status transition": "این تغییر وضعیت برای نوبت مجاز نیست.",
    "Cancellation deadline passed": "مهلت لغو این نوبت گذشته است.",
    "Time zone-aware start time required": "زمان ارسال‌شده معتبر نیست.",
}

CHAT_STATE: dict[int, dict] = {}
CHAT_STATE_TTL_SECONDS = 30 * 60
MAX_CHAT_STATE = 2000
RATE_LIMIT_REQUESTS = 30
RATE_LIMIT_WINDOW_SECONDS = 60.0


def log(message: str) -> None:
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    print(f"[{stamp}] {message}", flush=True)


def normalize_digits(value: str) -> str:
    table = str.maketrans(
        "۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩",
        "01234567890123456789",
    )
    return value.translate(table)


def escape(value: object) -> str:
    return html.escape(str(value), quote=False)


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


class EngineClient:
    """Small JSON client for the OmniBook Engine API."""

    def __init__(
        self,
        *,
        base_url: str,
        tenant_id: int,
        username: str,
        password: str,
        host_header: str = "",
        ca_cert: str = "",
        timeout: float = 15.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.tenant_id = tenant_id
        self.username = username
        self.password = password
        self.host_header = host_header
        self.timeout = timeout
        context = None
        if self.base_url.startswith("https://"):
            context = ssl.create_default_context(cafile=ca_cert or None)
        handlers: list[urllib.request.BaseHandler] = [urllib.request.ProxyHandler({})]
        if context is not None:
            handlers.append(urllib.request.HTTPSHandler(context=context))
        self.opener = urllib.request.build_opener(*handlers)
        self.access_token = ""
        self.expires_at = 0.0

    def _request(
        self,
        method: str,
        path: str,
        payload: dict | None = None,
        *,
        auth: bool = True,
        retry: bool = True,
    ):
        if auth and (not self.access_token or time.monotonic() >= self.expires_at):
            self.login()
        headers = {"Accept": "application/json"}
        if payload is not None:
            headers["Content-Type"] = "application/json"
        if self.host_header:
            headers["Host"] = self.host_header
        if auth and self.access_token:
            headers["Authorization"] = f"Bearer {self.access_token}"
        data = None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf8")
        request = urllib.request.Request(
            self.base_url + path, data=data, method=method, headers=headers
        )
        try:
            with self.opener.open(request, timeout=self.timeout) as response:
                body = response.read()
                if not body:
                    return None
                return json.loads(body.decode("utf8"))
        except urllib.error.HTTPError as error:
            body = error.read()
            code = "http_error"
            message = str(error.reason)
            try:
                parsed = json.loads(body.decode("utf8"))
                if isinstance(parsed, dict) and isinstance(parsed.get("error"), dict):
                    code = parsed["error"].get("code", code)
                    message = parsed["error"].get("message", message)
            except Exception:
                pass
            if auth and retry and error.code == 401:
                self.access_token = ""
                self.expires_at = 0.0
                return self._request(method, path, payload, auth=auth, retry=False)
            raise ApiError(error.code, code, message) from None
        except urllib.error.URLError as error:
            raise ApiError(0, "network_error", "Engine is not reachable") from error

    def login(self) -> None:
        result = self._request(
            "POST",
            "/v1/auth/token",
            {
                "tenant_id": self.tenant_id,
                "username": self.username,
                "password": self.password,
            },
            auth=False,
            retry=False,
        )
        self.access_token = result["access_token"]
        self.expires_at = time.monotonic() + max(30, int(result.get("expires_in", 600)) - 45)

    def call(self, method: str, path: str, payload: dict | None = None):
        return self._request(method, path, payload)

    def list_all(self, resource: str, limit: int = 100) -> list[dict]:
        items: list[dict] = []
        cursor = None
        while True:
            query = {"limit": str(limit)}
            if cursor is not None:
                query["after"] = str(cursor)
            page = self.call("GET", f"/v1/{resource}?{urllib.parse.urlencode(query)}")
            if not isinstance(page, dict):
                break
            items.extend(page.get("items") or [])
            cursor = page.get("next_cursor")
            if cursor is None:
                break
        return items

    def availability(self, pair_id: int, day: date, step_minutes: int = 30) -> list[str]:
        query = urllib.parse.urlencode(
            {
                "resource_service_id": str(pair_id),
                "day": day.isoformat(),
                "step_minutes": str(step_minutes),
            }
        )
        result = self.call("GET", f"/v1/availability?{query}")
        return result if isinstance(result, list) else []


class TelegramClient:
    def __init__(self, token: str, timeout: float = 15.0) -> None:
        self.base_url = f"https://api.telegram.org/bot{token}"
        self.timeout = timeout
        # Talk to Telegram directly instead of inheriting unrelated proxy settings.
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def _call(self, method: str, payload: dict | None = None, *, timeout: float | None = None):
        data = json.dumps(payload or {}, ensure_ascii=False).encode("utf8")
        request = urllib.request.Request(
            f"{self.base_url}/{method}",
            data=data,
            method="POST",
            headers={"Content-Type": "application/json"},
        )
        try:
            with self.opener.open(request, timeout=timeout or self.timeout) as response:
                parsed = json.loads(response.read().decode("utf8"))
                if not parsed.get("ok"):
                    log(f"Telegram {method} error: {parsed.get('description')}")
                    return None
                return parsed.get("result")
        except urllib.error.HTTPError as error:
            description = ""
            try:
                parsed = json.loads(error.read().decode("utf8"))
                description = parsed.get("description", "")
            except Exception:
                pass
            log(f"Telegram {method} HTTP {error.code}: {description}")
            return None
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            log(f"Telegram {method} network error: {type(error).__name__}")
            return None

    def get_updates(self, offset: int | None) -> list[dict]:
        payload: dict = {
            "timeout": 25,
            "allowed_updates": ["message", "callback_query"],
        }
        if offset is not None:
            payload["offset"] = offset
        result = self._call("getUpdates", payload, timeout=40)
        return result if isinstance(result, list) else []

    def delete_webhook(self) -> None:
        self._call("deleteWebhook", {"drop_pending_updates": False})

    def send_message(self, chat_id: int, text: str, reply_markup: dict | None = None) -> None:
        if len(text) > 4096:
            text = text[:4090] + "\n…"
        payload: dict = {
            "chat_id": chat_id,
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }
        if reply_markup:
            payload["reply_markup"] = reply_markup
        self._call("sendMessage", payload)

    def edit_reply_markup(self, chat_id: int, message_id: int) -> None:
        self._call(
            "editMessageReplyMarkup",
            {"chat_id": chat_id, "message_id": message_id, "reply_markup": {"inline_keyboard": []}},
        )

    def answer_callback(self, callback_id: str, text: str = "") -> None:
        self._call("answerCallbackQuery", {"callback_query_id": callback_id, "text": text})


def inline(rows: list[list[tuple[str, str]]]) -> dict:
    return {
        "inline_keyboard": [
            [{"text": text, "callback_data": data} for text, data in row] for row in rows
        ]
    }


class Bot:
    def __init__(
        self,
        *,
        engine: EngineClient,
        telegram: TelegramClient,
        tenant_id: int,
        timezone_name: str,
        allowed_user_ids: set[int] | None = None,
        rate_limit_requests: int = RATE_LIMIT_REQUESTS,
        rate_limit_window: float = RATE_LIMIT_WINDOW_SECONDS,
    ) -> None:
        self.engine = engine
        self.telegram = telegram
        self.tenant_id = tenant_id
        self.tz = ZoneInfo(timezone_name)
        self.allowed_user_ids = set(allowed_user_ids or ())
        self.rate_limit_requests = max(1, int(rate_limit_requests))
        self.rate_limit_window = max(1.0, float(rate_limit_window))
        self.chat_customers: dict[str, list[int]] = {}
        self._recent_requests: dict[int, deque[float]] = {}

    # ------------------------------------------------------- guards and state
    def remember_customer(self, chat_id: int, customer_id: int) -> None:
        key = str(chat_id)
        ids = self.chat_customers.setdefault(key, [])
        if customer_id not in ids:
            ids.append(customer_id)

    def _is_allowed(self, chat_id: int) -> bool:
        return not self.allowed_user_ids or chat_id in self.allowed_user_ids

    def _allow_request(self, chat_id: int) -> bool:
        now = time.monotonic()
        recent = self._recent_requests.setdefault(chat_id, deque())
        while recent and now - recent[0] > self.rate_limit_window:
            recent.popleft()
        if len(recent) >= self.rate_limit_requests:
            return False
        recent.append(now)
        if len(self._recent_requests) > MAX_CHAT_STATE:
            oldest = min(self._recent_requests, key=lambda key: self._recent_requests[key][-1])
            self._recent_requests.pop(oldest, None)
        return True

    def _get_state(self, chat_id: int) -> dict | None:
        state = CHAT_STATE.get(chat_id)
        if state is None:
            return None
        if time.monotonic() - float(state.get("updated_at", 0.0)) > CHAT_STATE_TTL_SECONDS:
            CHAT_STATE.pop(chat_id, None)
            return None
        return state

    def _set_state(self, chat_id: int, state: dict) -> None:
        if chat_id not in CHAT_STATE and len(CHAT_STATE) >= MAX_CHAT_STATE:
            oldest = min(CHAT_STATE, key=lambda key: CHAT_STATE[key].get("updated_at", 0.0))
            CHAT_STATE.pop(oldest, None)
        state["updated_at"] = time.monotonic()
        CHAT_STATE[chat_id] = state

    # ------------------------------------------------------------------ helpers
    def money(self, amount: object, currency: object) -> str:
        try:
            value = f"{float(str(amount)):,.0f}"
        except (TypeError, ValueError):
            value = str(amount)
        return f"{value} {currency}"

    def local_time(self, iso_value: str) -> str:
        try:
            moment = datetime.fromisoformat(iso_value.replace("Z", "+00:00"))
            return moment.astimezone(self.tz).strftime("%Y-%m-%d %H:%M")
        except (TypeError, ValueError):
            return str(iso_value)

    def status_label(self, status: str) -> str:
        return STATUS_LABELS.get(status, status)

    def error_text(self, error: ApiError) -> str:
        if error.status == 429:
            return "تعداد درخواست‌ها زیاد است؛ چند لحظه بعد دوباره تلاش کنید."
        if error.status == 0:
            return "ارتباط با سرویس OmniBook برقرار نشد؛ لطفاً کمی بعد دوباره تلاش کنید."
        if error.status in (401, 403):
            return "دسترسی ربات به سرویس OmniBook برقرار نشد. تنظیمات حساب سرویس را بررسی کنید."
        mapped = ERROR_LABELS.get(error.message)
        if mapped:
            return mapped
        return f"خطا در انجام عملیات: {escape(error.message)}"

    def main_menu(self) -> dict:
        return inline(
            [
                [("📋 سرویس‌ها", "m|services")],
                [("📝 رزرو نوبت", "m|book")],
                [("🗓 نوبت‌های من", "m|my")],
                [("❌ لغو نوبت", "m|cancel")],
                [("ℹ️ راهنما", "m|help")],
            ]
        )

    def catalog(self) -> tuple[list[dict], list[dict], dict[int, dict]]:
        services = [
            item
            for item in self.engine.list_all("services")
            if item.get("status") == "ACTIVE"
        ]
        links = [
            item
            for item in self.engine.list_all("resource-services")
            if item.get("status") == "ACTIVE"
        ]
        pair_by_service: dict[int, dict] = {}
        for link in links:
            service_id = link.get("service_id")
            if service_id not in pair_by_service:
                pair_by_service[service_id] = link
        return services, links, pair_by_service

    def service_rows(self, services: list[dict], pair_by_service: dict[int, dict]) -> list[list[tuple[str, str]]]:
        rows: list[list[tuple[str, str]]] = []
        for service in services:
            pair = pair_by_service.get(service["id"])
            if not pair:
                continue
            label = (
                f"{service['title']} — {service['duration_minutes']} دقیقه — "
                f"{self.money(service.get('base_price'), service.get('currency'))}"
            )
            rows.append([(label[:60], f"svc|{pair['id']}|{service['id']}")])
        return rows

    def show_services(self, chat_id: int) -> None:
        try:
            services, _, pair_by_service = self.catalog()
        except ApiError as error:
            self.telegram.send_message(chat_id, self.error_text(error))
            return
        rows = self.service_rows(services, pair_by_service)
        if not rows:
            self.telegram.send_message(
                chat_id,
                "هنوز سرویس فعالی برای رزرو تعریف نشده است. ابتدا داده‌های نمونه را اجرا کنید.",
            )
            return
        lines = ["<b>سرویس‌های قابل رزرو</b>", ""]
        for service in services:
            if service["id"] not in pair_by_service:
                continue
            description = service.get("description")
            lines.append(
                f"• <b>{escape(service['title'])}</b> — {service['duration_minutes']} دقیقه — "
                f"{escape(self.money(service.get('base_price'), service.get('currency')))}"
            )
            if description:
                lines.append(f"  {escape(description)}")
        lines.append("")
        lines.append("برای شروع رزرو، سرویس موردنظر را انتخاب کنید یا /book را بزنید.")
        self.telegram.send_message(chat_id, "\n".join(lines), inline(rows))

    def show_book_menu(self, chat_id: int) -> None:
        CHAT_STATE.pop(chat_id, None)
        try:
            services, _, pair_by_service = self.catalog()
        except ApiError as error:
            self.telegram.send_message(chat_id, self.error_text(error))
            return
        rows = self.service_rows(services, pair_by_service)
        if not rows:
            self.telegram.send_message(
                chat_id,
                "سرویس فعالی برای رزرو پیدا نشد. ابتدا داده‌های نمونه پروژه را وارد کنید.",
            )
            return
        self.telegram.send_message(
            chat_id,
            "<b>کدام سرویس را می‌خواهید رزرو کنید؟</b>",
            inline(rows),
        )

    @staticmethod
    def chat_membership_code(chat_id: int) -> str:
        return f"TG-CHAT-{chat_id}"

    def chat_customer_ids(self, chat_id: int) -> list[int]:
        key = str(chat_id)
        if key not in self.chat_customers:
            customer_id = self.find_chat_customer(chat_id)
            if customer_id is not None:
                self.chat_customers[key] = [customer_id]
        return list(self.chat_customers.get(key, []))

    def find_chat_customer(self, chat_id: int) -> int | None:
        wanted_code = self.chat_membership_code(chat_id)
        for row in self.engine.list_all("customers"):
            if row.get("membership_code") == wanted_code:
                customer_id = int(row["id"])
                self.remember_customer(chat_id, customer_id)
                return customer_id
        return None

    def find_or_create_customer(self, chat_id: int, full_name: str, phone: str) -> int:
        # A Telegram chat owns only the customer record created for that same chat.
        # Never attach a chat to a pre-existing customer based on an unverified phone
        # number: knowing someone else's phone must not expose their appointments.
        existing_id = self.find_chat_customer(chat_id)
        if existing_id is not None:
            return existing_id

        wanted_phone = normalize_digits(phone).strip()
        parts = full_name.split()
        first_name = parts[0] if parts else "مشتری"
        last_name = " ".join(parts[1:]) if len(parts) > 1 else None
        payload: dict = {
            "membership_code": self.chat_membership_code(chat_id),
            "first_name": first_name,
            "custom_data": {},
        }
        if last_name:
            payload["last_name"] = last_name
        created = self.engine.call("POST", "/v1/customers", payload)
        customer_id = int(created["id"])
        self.engine.call(
            "POST",
            "/v1/customer-phones",
            {
                "customer_id": customer_id,
                "phone_number": wanted_phone,
                "label": "Telegram",
            },
        )
        self.remember_customer(chat_id, customer_id)
        return customer_id

    def show_my_appointments(self, chat_id: int) -> None:
        try:
            customer_ids = self.chat_customer_ids(chat_id)
            if not customer_ids:
                self.telegram.send_message(
                    chat_id,
                    "هنوز مشتری‌ای به این گفتگو متصل نشده است. با /book یک نوبت رزرو کنید.",
                )
                return
            appointments = self.engine.list_all("appointments")
            services, _, pair_by_service = self.catalog()
            service_by_id = {item["id"]: item for item in services}
            pair_service = {
                pair_id: service_by_id.get(link.get("service_id"))
                for pair_id, link in pair_by_service.items()
            }
            mine = [
                item
                for item in appointments
                if item.get("customer_id") in customer_ids
            ]
            mine.sort(key=lambda item: item["id"], reverse=True)
            if not mine:
                self.telegram.send_message(
                    chat_id, "برای شما هنوز نوبتی ثبت نشده است. با /book شروع کنید."
                )
                return
            lines = ["<b>🗓 نوبت‌های شما</b>", ""]
            for item in mine[:10]:
                pair_id = item.get("resource_service_id")
                service = pair_service.get(pair_id)
                service_title = service["title"] if service else f"سرویس #{pair_id}"
                lines.append(
                    f"• <b>#{item['id']} — {escape(service_title)}</b>\n"
                    f"  زمان: {escape(self.local_time(item['start_at']))}\n"
                    f"  وضعیت: {escape(self.status_label(item['status']))}\n"
                    f"  مبلغ: {escape(self.money(item.get('amount_at_booking'), item.get('currency')))}\n"
                    f"  کد پیگیری: <code>{escape(item['tracking_code'])}</code>\n"
                    f"  تاریخچه: /history {item['id']}"
                )
            lines.append("")
            lines.append("برای لغو نوبت از /cancel استفاده کنید.")
            self.telegram.send_message(chat_id, "\n".join(lines))
        except ApiError as error:
            self.telegram.send_message(chat_id, self.error_text(error))

    def show_cancel_menu(self, chat_id: int) -> None:
        try:
            customer_ids = self.chat_customer_ids(chat_id)
            if not customer_ids:
                self.telegram.send_message(
                    chat_id, "نوبت فعالی برای این گفتگو پیدا نشد. ابتدا با /book نوبت بگیرید."
                )
                return
            appointments = self.engine.list_all("appointments")
            services, _, pair_by_service = self.catalog()
            service_by_id = {item["id"]: item for item in services}
            active = [
                item
                for item in appointments
                if item.get("customer_id") in customer_ids
                and item.get("status") in ("PENDING", "CONFIRMED")
            ]
            if not active:
                self.telegram.send_message(chat_id, "نوبت فعالی برای لغو وجود ندارد.")
                return
            rows: list[list[tuple[str, str]]] = []
            lines = ["<b>کدام نوبت را می‌خواهید لغو کنید؟</b>", ""]
            for item in active:
                link = pair_by_service.get(item.get("resource_service_id"))
                service = service_by_id.get(link.get("service_id")) if link else None
                title = service["title"] if service else "سرویس"
                lines.append(
                    f"• #{item['id']} — {escape(title)} — "
                    f"{escape(self.local_time(item['start_at']))} — "
                    f"{escape(self.status_label(item['status']))}"
                )
                rows.append(
                    [
                        (
                            f"لغو #{item['id']} ({self.local_time(item['start_at'])})"[:60],
                            f"cx|{item['id']}",
                        )
                    ]
                )
            self.telegram.send_message(chat_id, "\n".join(lines), inline(rows))
        except ApiError as error:
            self.telegram.send_message(chat_id, self.error_text(error))

    def show_history(self, chat_id: int, appointment_id: int) -> None:
        try:
            customer_ids = self.chat_customer_ids(chat_id)
            appointment = self.engine.call("GET", f"/v1/appointments/{appointment_id}")
            if appointment.get("customer_id") not in customer_ids:
                self.telegram.send_message(
                    chat_id, "تاریخچه این نوبت برای این گفتگو قابل نمایش نیست."
                )
                return
            events = self.engine.call("GET", f"/v1/appointments/{appointment_id}/events?limit=100")
            if not isinstance(events, list) or not events:
                self.telegram.send_message(chat_id, "تاریخچه‌ای برای این نوبت ثبت نشده است.")
                return
            lines = [f"<b>📜 تاریخچه نوبت #{appointment_id}</b>", ""]
            for event in events:
                previous = event.get("from_status")
                transition = (
                    f"{self.status_label(previous)} → " if previous else ""
                ) + self.status_label(event.get("to_status", ""))
                line = (
                    f"• مرحله {event.get('sequence_no')} — "
                    f"{escape(self.local_time(event.get('changed_at', '')))} — {escape(transition)}"
                )
                if event.get("reason"):
                    line += f" — دلیل: {escape(event['reason'])}"
                lines.append(line)
            self.telegram.send_message(chat_id, "\n".join(lines))
        except ApiError as error:
            self.telegram.send_message(chat_id, self.error_text(error))

    # ----------------------------------------------------------------- callbacks
    def on_callback(self, callback: dict) -> None:
        callback_id = callback.get("id", "")
        data = callback.get("data", "")
        message = callback.get("message") or {}
        chat = message.get("chat") or {}
        chat_id = chat.get("id")
        if chat_id is None:
            self.telegram.answer_callback(callback_id)
            return
        chat_id = int(chat_id)
        if chat.get("type") != "private":
            self.telegram.answer_callback(
                callback_id, "ربات فقط در گفتگوی خصوصی با شما کار می‌کند."
            )
            return
        if not self._is_allowed(chat_id):
            self.telegram.answer_callback(callback_id, "دسترسی به این ربات برای شما فعال نیست.")
            return
        if not self._allow_request(chat_id):
            self.telegram.answer_callback(
                callback_id, "تعداد درخواست‌ها زیاد است؛ کمی بعد دوباره تلاش کنید."
            )
            return
        self.telegram.answer_callback(callback_id)
        parts = data.split("|") if data else []
        try:
            if data == "m|services":
                self.show_services(chat_id)
            elif data == "m|book":
                self.show_book_menu(chat_id)
            elif data == "m|my":
                self.show_my_appointments(chat_id)
            elif data == "m|cancel":
                self.show_cancel_menu(chat_id)
            elif data == "m|help":
                self.send_help(chat_id)
            elif len(parts) == 3 and parts[0] == "svc":
                self.start_booking(chat_id, int(parts[1]), int(parts[2]))
            elif len(parts) == 2 and parts[0] == "tm":
                self.choose_slot(chat_id, int(parts[1]))
            elif len(parts) == 2 and parts[0] == "cx":
                self.cancel_appointment(chat_id, int(parts[1]), message.get("message_id"))
            else:
                self.telegram.send_message(chat_id, "این دکمه دیگر معتبر نیست. از /start استفاده کنید.")
        except (ValueError, KeyError):
            self.telegram.send_message(chat_id, "درخواست نامعتبر است. از /start استفاده کنید.")
        except ApiError as error:
            self.telegram.send_message(chat_id, self.error_text(error))
        except Exception as error:  # keep the polling loop alive
            log(f"Callback handler failure: {type(error).__name__}")
            self.telegram.send_message(chat_id, "خطای غیرمنتظره‌ای رخ داد؛ دوباره تلاش کنید.")

    def start_booking(self, chat_id: int, pair_id: int, service_id: int) -> None:
        services, _, pair_by_service = self.catalog()
        service = next((item for item in services if item["id"] == service_id), None)
        pair = pair_by_service.get(service_id)
        if service is None or pair is None or int(pair["id"]) != pair_id:
            self.telegram.send_message(
                chat_id, "این سرویس دیگر فعال نیست. لطفاً /services را دوباره بزنید."
            )
            return
        self._set_state(
            chat_id,
            {
                "mode": "awaiting_date",
                "pair_id": pair_id,
                "service_id": service_id,
                "service_title": service["title"],
            },
        )
        tomorrow = datetime.now(self.tz).date()
        self.telegram.send_message(
            chat_id,
            f"سرویس انتخاب‌شده: <b>{escape(service['title'])}</b>\n"
            f"مدت: {service['duration_minutes']} دقیقه — "
            f"قیمت: {escape(self.money(service.get('base_price'), service.get('currency')))}\n\n"
            f"تاریخ را به شکل <code>YYYY-MM-DD</code> وارد کنید؛ "
            f"مثلاً <code>{tomorrow.isoformat()}</code>.\n"
            "برای انصراف /start را بزنید.",
        )

    def choose_slot(self, chat_id: int, index: int) -> None:
        state = self._get_state(chat_id)
        if not state or state.get("mode") != "awaiting_slot":
            self.telegram.send_message(chat_id, "زمان انتخاب‌شده منقضی شده است؛ دوباره /book را بزنید.")
            return
        slots = state.get("slots") or []
        if index < 0 or index >= len(slots):
            self.telegram.send_message(chat_id, "زمان انتخاب‌شده معتبر نیست؛ دوباره /book را بزنید.")
            return
        start_iso = slots[index]
        self._set_state(
            chat_id,
            {
                **state,
                "mode": "awaiting_customer",
                "start_iso": start_iso,
                "slots": [],
            },
        )
        self.telegram.send_message(
            chat_id,
            f"زمان انتخاب‌شده: <b>{escape(self.local_time(start_iso))}</b>\n\n"
            "نام و شماره تلفن را در یک پیام با جداکننده | بفرستید؛\n"
            "مثلاً: <code>سارا محمدی | 09121234567</code>",
        )

    # ------------------------------------------------------------------ messages
    def send_help(self, chat_id: int) -> None:
        self.telegram.send_message(
            chat_id,
            "<b>راهنمای ربات OmniBook</b>\n\n"
            "/services — مشاهده سرویس‌های فعال\n"
            "/book — رزرو نوبت جدید\n"
            "/my — مشاهده نوبت‌های این گفتگو\n"
            "/cancel — لغو نوبت فعال\n"
            "/history &lt;شماره نوبت&gt; — مشاهده تاریخچه تغییر وضعیت\n"
            "/help — همین راهنما\n\n"
            "این ربات از طریق HTTP API به OmniBook Engine متصل است و داده‌ها را در "
            "جدول‌های Customers، CustomerPhones، Appointments، AppointmentLogs و Services "
            "ثبت و خوانده می‌کند.",
            self.main_menu(),
        )

    def on_message(self, message: dict) -> None:
        chat = message.get("chat") or {}
        chat_id = chat.get("id")
        text = (message.get("text") or "").strip()
        if chat_id is None or not text:
            return
        chat_id = int(chat_id)
        if chat.get("type") != "private":
            self.telegram.send_message(
                chat_id, "ربات فقط در گفتگوی خصوصی با شما کار می‌کند. ابتدا ربات را باز کنید."
            )
            return
        if not self._is_allowed(chat_id):
            self.telegram.send_message(chat_id, "دسترسی به این ربات برای شما فعال نیست.")
            return
        if not self._allow_request(chat_id):
            self.telegram.send_message(
                chat_id, "تعداد درخواست‌ها زیاد است؛ لطفاً کمی بعد دوباره تلاش کنید."
            )
            return
        raw_command = text.split()[0] if text.startswith("/") else ""
        command = raw_command.split("@", 1)[0].lower() if raw_command else ""

        try:
            if command in ("/start", "/help"):
                CHAT_STATE.pop(chat_id, None)
                if command == "/start":
                    self.telegram.send_message(
                        chat_id,
                        "<b>به ربات رزرو OmniBook خوش آمدید 👋</b>\n\n"
                        "از منوی زیر سرویس‌ها را ببینید، نوبت رزرو کنید، نوبت‌های خود را "
                        "ببینید یا نوبت فعال را لغو کنید.",
                        self.main_menu(),
                    )
                else:
                    self.send_help(chat_id)
                return
            if command == "/services":
                CHAT_STATE.pop(chat_id, None)
                self.show_services(chat_id)
                return
            if command == "/book":
                self.show_book_menu(chat_id)
                return
            if command == "/my":
                CHAT_STATE.pop(chat_id, None)
                self.show_my_appointments(chat_id)
                return
            if command == "/cancel":
                CHAT_STATE.pop(chat_id, None)
                self.show_cancel_menu(chat_id)
                return
            if command == "/history":
                parts = text.split()
                if len(parts) < 2 or not normalize_digits(parts[1]).isdigit():
                    self.telegram.send_message(chat_id, "شماره نوبت را به شکل /history 12 وارد کنید.")
                    return
                self.show_history(chat_id, int(normalize_digits(parts[1])))
                return

            state = self._get_state(chat_id)
            if state is None:
                self.telegram.send_message(
                    chat_id, "دستور را متوجه نشدم. از منوی زیر یکی از گزینه‌ها را انتخاب کنید یا /help را بزنید.",
                    self.main_menu(),
                )
                return
            mode = state.get("mode")
            if mode == "awaiting_date":
                self.handle_date(chat_id, state, text)
            elif mode == "awaiting_customer":
                self.handle_customer_details(chat_id, state, text)
            else:
                self.telegram.send_message(chat_id, "لطفاً از دکمه‌های پیام قبلی استفاده کنید.")
        except ApiError as error:
            self.telegram.send_message(chat_id, self.error_text(error))
        except Exception as error:
            log(f"Message handler failure: {type(error).__name__}")
            self.telegram.send_message(chat_id, "خطای غیرمنتظره‌ای رخ داد؛ لطفاً دوباره تلاش کنید.")

    def handle_date(self, chat_id: int, state: dict, text: str) -> None:
        normalized = normalize_digits(text).strip().replace("/", "-").replace(".", "-")
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", normalized):
            self.telegram.send_message(
                chat_id, "قالب تاریخ درست نیست. لطفاً به شکل <code>YYYY-MM-DD</code> بفرستید."
            )
            return
        try:
            day = date.fromisoformat(normalized)
        except ValueError:
            self.telegram.send_message(chat_id, "این تاریخ معتبر نیست. یک تاریخ دیگر بفرستید.")
            return
        slots = self.engine.availability(int(state["pair_id"]), day)
        if not slots:
            self.telegram.send_message(
                chat_id,
                "برای این روز زمان آزادی وجود ندارد. روز دیگری را به شکل <code>YYYY-MM-DD</code> بفرستید.",
            )
            return
        shown = slots[:16]
        rows: list[list[tuple[str, str]]] = []
        row: list[tuple[str, str]] = []
        for index, iso_value in enumerate(shown):
            moment = datetime.fromisoformat(iso_value.replace("Z", "+00:00")).astimezone(self.tz)
            row.append((moment.strftime("%H:%M"), f"tm|{index}"))
            if len(row) == 4:
                rows.append(row)
                row = []
        if row:
            rows.append(row)
        self._set_state(
            chat_id,
            {
                **state,
                "mode": "awaiting_slot",
                "slots": shown,
                "day": day.isoformat(),
            },
        )
        count_note = "" if len(slots) <= len(shown) else f"\n(نمایش {len(shown)} زمان اول از {len(slots)} زمان آزاد)"
        self.telegram.send_message(
            chat_id,
            f"<b>زمان‌های آزاد {day.isoformat()}</b> (به وقت {escape(str(self.tz))}){count_note}\n"
            "یکی از زمان‌ها را انتخاب کنید:",
            inline(rows),
        )

    def handle_customer_details(self, chat_id: int, state: dict, text: str) -> None:
        parts = [part.strip() for part in re.split(r"[|\n]", text, maxsplit=1)]
        if len(parts) != 2 or not parts[0] or not parts[1]:
            self.telegram.send_message(
                chat_id,
                "لطفاً نام و شماره تلفن را با جداکننده | بفرستید؛ مثلاً:\n"
                "<code>سارا محمدی | 09121234567</code>",
            )
            return
        full_name, raw_phone = parts
        full_name = full_name.strip()
        if len(full_name) > 100:
            self.telegram.send_message(chat_id, "نام واردشده بیش از حد طولانی است.")
            return
        phone = normalize_digits(raw_phone).strip()
        if not re.fullmatch(r"\+?\d{5,20}", phone):
            self.telegram.send_message(
                chat_id, "شماره تلفن معتبر نیست؛ فقط رقم وارد کنید (مثلاً 09121234567)."
            )
            return
        try:
            customer_id = self.find_or_create_customer(chat_id, full_name, phone)
            appointment = self.engine.call(
                "POST",
                "/v1/appointments",
                {
                    "customer_id": customer_id,
                    "resource_service_id": int(state["pair_id"]),
                    "start_at": state["start_iso"],
                },
            )
        except ApiError as error:
            CHAT_STATE.pop(chat_id, None)
            self.telegram.send_message(chat_id, self.error_text(error), self.main_menu())
            return
        CHAT_STATE.pop(chat_id, None)
        self.telegram.send_message(
            chat_id,
            "<b>✅ نوبت شما با موفقیت ثبت شد</b>\n\n"
            f"• سرویس: <b>{escape(state['service_title'])}</b>\n"
            f"• زمان: <b>{escape(self.local_time(appointment['start_at']))}</b>\n"
            f"• مشتری: {escape(full_name)} — {escape(phone)}\n"
            f"• شماره نوبت: <b>#{appointment['id']}</b>\n"
            f"• کد پیگیری: <code>{escape(appointment['tracking_code'])}</code>\n"
            f"• وضعیت: {escape(self.status_label(appointment['status']))}\n"
            f"• مبلغ: {escape(self.money(appointment.get('amount_at_booking'), appointment.get('currency')))}\n\n"
            "برای مشاهده نوبت‌ها /my و برای لغو /cancel را بزنید.",
            self.main_menu(),
        )

    def cancel_appointment(self, chat_id: int, appointment_id: int, message_id: int | None) -> None:
        customer_ids = self.chat_customer_ids(chat_id)
        appointment = self.engine.call("GET", f"/v1/appointments/{appointment_id}")
        if appointment.get("customer_id") not in customer_ids:
            self.telegram.send_message(chat_id, "این نوبت متعلق به این گفتگو نیست.")
            return
        if appointment.get("status") not in ("PENDING", "CONFIRMED"):
            self.telegram.send_message(
                chat_id,
                f"این نوبت در وضعیت «{self.status_label(appointment.get('status', ''))}» است و قابل لغو نیست.",
            )
            return
        updated = self.engine.call(
            "POST",
            f"/v1/appointments/{appointment_id}/status",
            {
                "new_status": "CANCELLED_BY_CUSTOMER",
                "reason": "Cancelled through the Telegram bot",
            },
        )
        if message_id:
            self.telegram.edit_reply_markup(chat_id, int(message_id))
        self.telegram.send_message(
            chat_id,
            f"<b>✅ نوبت #{appointment_id} لغو شد.</b>\n"
            f"وضعیت جدید: {escape(self.status_label(updated['status']))}\n"
            f"کد پیگیری: <code>{escape(updated['tracking_code'])}</code>\n"
            f"تاریخچه: /history {appointment_id}",
            self.main_menu(),
        )

    # ------------------------------------------------------------------ polling
    def process_update(self, update: dict) -> None:
        if len(CHAT_STATE) > 100:
            self._prune_expired_states()
        if "message" in update:
            self.on_message(update["message"])
        elif "callback_query" in update:
            self.on_callback(update["callback_query"])

    def _prune_expired_states(self) -> None:
        now = time.monotonic()
        expired = [
            chat_id
            for chat_id, state in CHAT_STATE.items()
            if now - float(state.get("updated_at", 0.0)) > CHAT_STATE_TTL_SECONDS
        ]
        for chat_id in expired:
            CHAT_STATE.pop(chat_id, None)


def env_int(name: str, default: int | None = None) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw:
        if default is None:
            raise SystemExit(f"Missing required environment variable: {name}")
        return default
    return int(raw)


def main() -> None:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        raise SystemExit("TELEGRAM_BOT_TOKEN is required")
    tenant_id = env_int("OMNIBOOK_BOT_TENANT_ID", 1)
    username = os.environ.get("OMNIBOOK_BOT_USERNAME", "bot_service").strip()
    password = os.environ.get("OMNIBOOK_BOT_PASSWORD", "").strip()
    if not password:
        raise SystemExit("OMNIBOOK_BOT_PASSWORD is required")

    engine = EngineClient(
        base_url=os.environ.get("ENGINE_URL", "http://api:8000"),
        tenant_id=tenant_id,
        username=username,
        password=password,
        host_header=os.environ.get("ENGINE_HOST_HEADER", "localhost").strip(),
        ca_cert=os.environ.get("ENGINE_CA_CERT", "").strip(),
    )
    allowed_user_ids: set[int] = set()
    raw_allowlist = os.environ.get("TELEGRAM_ALLOWED_USER_IDS", "").strip()
    if raw_allowlist:
        for part in raw_allowlist.split(","):
            part = part.strip()
            if not part:
                continue
            try:
                allowed_user_ids.add(int(part))
            except ValueError:
                raise SystemExit("TELEGRAM_ALLOWED_USER_IDS must be comma-separated integers") from None
    telegram = TelegramClient(token)
    bot = Bot(
        engine=engine,
        telegram=telegram,
        tenant_id=tenant_id,
        timezone_name=os.environ.get("TENANT_TIMEZONE", "Asia/Tehran").strip(),
        allowed_user_ids=allowed_user_ids,
    )

    log(f"Starting Telegram bot for tenant {tenant_id} as {username}")
    me = telegram._call("getMe")
    if isinstance(me, dict):
        log(f"Telegram identity: @{me.get('username', 'unknown')}")
    telegram.delete_webhook()

    offset: int | None = None
    while True:
        try:
            updates = telegram.get_updates(offset)
            for update in updates:
                update_id = update.get("update_id")
                if isinstance(update_id, int):
                    offset = update_id + 1
                try:
                    bot.process_update(update)
                except ApiError as error:
                    log(f"Engine API error during update: {error.status} {error.code}")
                except Exception as error:
                    log(f"Unhandled update error: {type(error).__name__}")
            if not updates:
                time.sleep(0.2)
        except KeyboardInterrupt:
            log("Bot stopped")
            return
        except Exception as error:
            log(f"Polling loop error: {type(error).__name__}")
            time.sleep(2.0)


if __name__ == "__main__":
    sys.exit(main())
