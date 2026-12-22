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

DEFAULT_LANGUAGE = "en"
SUPPORTED_LANGUAGES = ("en", "fa")
LANGUAGE_NAMES = {"en": "English", "fa": "فارسی"}
MAX_CHAT_LANGUAGES = 5000

ERROR_KEYS = {
    "Time is unavailable": "err_time_unavailable",
    "Active booking limit reached": "err_active_booking_limit",
    "New booking cannot start in the past": "err_past_time",
    "Booking target is inactive": "err_target_inactive",
    "Invalid status transition": "err_invalid_transition",
    "Cancellation deadline passed": "err_cancellation_deadline",
    "Time zone-aware start time required": "err_invalid_time",
}

TEXTS: dict[str, dict[str, str]] = {
    "en": {
        "private_only": (
            "This bot only works in private chats. Please open a private chat with the bot."
        ),
        "not_allowed": "You are not allowed to use this bot.",
        "rate_limited": "Too many requests; please try again in a moment.",
        "unexpected_error": "An unexpected error occurred; please try again.",
        "invalid_request": "Invalid request. Use /start.",
        "stale_button": "This button is no longer valid. Use /start.",
        "unknown_command": (
            "I didn't understand that command. Choose an option from the menu below "
            "or send /help."
        ),
        "use_buttons": "Please use the buttons from the previous message.",
        "err_network": "Could not reach the OmniBook service; please try again shortly.",
        "err_auth": (
            "The bot could not access the OmniBook service. "
            "Check the service account settings."
        ),
        "err_generic": "Operation failed: {message}",
        "err_time_unavailable": (
            "This time is no longer available; please choose another time or day."
        ),
        "err_active_booking_limit": (
            "The maximum number of active bookings for this customer has been reached; "
            "cancel one first."
        ),
        "err_past_time": "The selected time is in the past.",
        "err_target_inactive": "This service or booking calendar is inactive.",
        "err_invalid_transition": "This status change is not allowed for this booking.",
        "err_cancellation_deadline": "The cancellation deadline for this booking has passed.",
        "err_invalid_time": "The submitted time is not valid.",
        "status_PENDING": "Pending confirmation",
        "status_CONFIRMED": "Confirmed",
        "status_COMPLETED": "Completed",
        "status_NO_SHOW": "No-show",
        "status_CANCELLED_BY_CUSTOMER": "Cancelled by customer",
        "status_CANCELLED_BY_PROVIDER": "Cancelled by provider",
        "menu_services": "📋 Services",
        "menu_book": "📝 Book appointment",
        "menu_my": "🗓 My appointments",
        "menu_cancel": "❌ Cancel appointment",
        "menu_settings": "⚙️ Settings",
        "menu_help": "ℹ️ Help",
        "menu_back": "⬅️ Back",
        "choose_language": "🌐 Please choose your language:\nلطفاً زبان خود را انتخاب کنید:",
        "language_en": "🇬🇧 English",
        "language_fa": "🇮🇷 فارسی",
        "welcome": (
            "<b>Welcome to the OmniBook booking bot 👋</b>\n\n"
            "Use the menu below to browse services, book an appointment, view your "
            "appointments or cancel an active booking."
        ),
        "settings_title": (
            "⚙️ <b>Settings</b>\nCurrent language: <b>{language}</b>\n\n"
            "Choose your language:"
        ),
        "services_title": "<b>Bookable services</b>",
        "no_services_show": (
            "No active services are configured for booking yet. Run the demo seed first."
        ),
        "no_services_book": "No active service was found for booking. Run the demo seed first.",
        "duration": "{minutes} min",
        "services_hint": "Choose a service to start booking or send /book.",
        "book_choose_service": "<b>Which service would you like to book?</b>",
        "my_no_customer": (
            "No customer is linked to this chat yet. Book an appointment with /book."
        ),
        "my_empty": "You have no bookings yet. Start with /book.",
        "my_title": "<b>🗓 Your appointments</b>",
        "service_number": "Service #{id}",
        "my_item": (
            "• <b>#{id} — {title}</b>\n"
            "  Time: {time}\n"
            "  Status: {status}\n"
            "  Amount: {amount}\n"
            "  Tracking code: <code>{tracking_code}</code>\n"
            "  History: /history {id}"
        ),
        "my_cancel_hint": "Use /cancel to cancel an appointment.",
        "cancel_no_customer": (
            "No active booking was found for this chat. Book one with /book first."
        ),
        "cancel_empty": "There is no active booking to cancel.",
        "cancel_title": "<b>Which appointment would you like to cancel?</b>",
        "cancel_item": "• #{id} — {title} — {time} — {status}",
        "cancel_button": "Cancel #{id} ({time})",
        "default_service": "Service",
        "cancel_not_owned": "This appointment does not belong to this chat.",
        "cancel_not_allowed": (
            "This appointment is in status “{status}” and cannot be cancelled."
        ),
        "cancel_success": (
            "<b>✅ Appointment #{id} cancelled.</b>\n"
            "New status: {status}\n"
            "Tracking code: <code>{tracking_code}</code>\n"
            "History: /history {id}"
        ),
        "history_not_owned": "The history of this appointment cannot be shown for this chat.",
        "history_empty": "No history has been recorded for this appointment.",
        "history_title": "<b>📜 History of appointment #{id}</b>",
        "history_event": "• Step {sequence} — {time} — {transition}",
        "history_reason": " — Reason: {reason}",
        "history_usage": "Send the appointment number as /history 12.",
        "booking_inactive": "This service is no longer active. Please use /services again.",
        "booking_service_summary": (
            "Selected service: <b>{title}</b>\n"
            "Duration: {duration} — Price: {price}\n\n"
            "Enter the date as <code>YYYY-MM-DD</code>; for example <code>{tomorrow}</code>.\n"
            "Press /start to cancel."
        ),
        "slot_expired": "The selected time has expired; use /book again.",
        "slot_invalid": "The selected time is not valid; use /book again.",
        "slot_selected": (
            "Selected time: <b>{time}</b>\n\n"
            "Send your full name and phone number in one message separated by |;\n"
            "for example: <code>{example}</code>"
        ),
        "customer_example": "Sara Mohammadi | 09121234567",
        "date_invalid_format": (
            "Invalid date format. Please send it as <code>YYYY-MM-DD</code>."
        ),
        "date_invalid": "This date is not valid. Please send another date.",
        "date_no_slots": (
            "There are no available times on this day. "
            "Send another day as <code>YYYY-MM-DD</code>."
        ),
        "slots_title": (
            "<b>Available times on {day}</b> (timezone {timezone}){count_note}\n"
            "Choose a time:"
        ),
        "slots_count_note": "\n(Showing the first {shown} of {total} available times)",
        "customer_format": (
            "Please send your name and phone number separated by |, for example:\n"
            "<code>{example}</code>"
        ),
        "name_too_long": "The name is too long.",
        "phone_invalid": "Invalid phone number; use digits only (for example 09121234567).",
        "default_customer_name": "Customer",
        "booking_success": (
            "<b>✅ Your appointment has been booked successfully</b>\n\n"
            "• Service: <b>{title}</b>\n"
            "• Time: <b>{time}</b>\n"
            "• Customer: {customer} — {phone}\n"
            "• Appointment number: <b>#{id}</b>\n"
            "• Tracking code: <code>{tracking_code}</code>\n"
            "• Status: {status}\n"
            "• Amount: {amount}\n\n"
            "Use /my to view appointments and /cancel to cancel one."
        ),
        "help": (
            "<b>OmniBook bot help</b>\n\n"
            "/start — Main menu\n"
            "/services — Browse active services\n"
            "/book — Book a new appointment\n"
            "/my — View appointments for this chat\n"
            "/cancel — Cancel an active appointment\n"
            "/history &lt;appointment-id&gt; — View status history\n"
            "/settings — Change language\n"
            "/help — This help\n\n"
            "This bot is connected to OmniBook Engine through its HTTP API; customer and "
            "booking data is stored and read by the Engine."
        ),
    },
    "fa": {
        "private_only": "ربات فقط در گفتگوی خصوصی با شما کار می‌کند. ابتدا ربات را باز کنید.",
        "not_allowed": "دسترسی به این ربات برای شما فعال نیست.",
        "rate_limited": "تعداد درخواست‌ها زیاد است؛ لطفاً کمی بعد دوباره تلاش کنید.",
        "unexpected_error": "خطای غیرمنتظره‌ای رخ داد؛ لطفاً دوباره تلاش کنید.",
        "invalid_request": "درخواست نامعتبر است. از /start استفاده کنید.",
        "stale_button": "این دکمه دیگر معتبر نیست. از /start استفاده کنید.",
        "unknown_command": (
            "دستور را متوجه نشدم. از منوی زیر یکی از گزینه‌ها را انتخاب کنید "
            "یا /help را بزنید."
        ),
        "use_buttons": "لطفاً از دکمه‌های پیام قبلی استفاده کنید.",
        "err_network": "ارتباط با سرویس OmniBook برقرار نشد؛ لطفاً کمی بعد دوباره تلاش کنید.",
        "err_auth": (
            "دسترسی ربات به سرویس OmniBook برقرار نشد. "
            "تنظیمات حساب سرویس را بررسی کنید."
        ),
        "err_generic": "خطا در انجام عملیات: {message}",
        "err_time_unavailable": "این زمان دیگر آزاد نیست؛ لطفاً زمان یا روز دیگری انتخاب کنید.",
        "err_active_booking_limit": (
            "حداکثر تعداد نوبت‌های فعال برای این مشتری تکمیل شده است؛ "
            "ابتدا یکی از نوبت‌ها را لغو کنید."
        ),
        "err_past_time": "زمان انتخاب‌شده در گذشته است.",
        "err_target_inactive": "این سرویس یا تقویم رزرو غیرفعال است.",
        "err_invalid_transition": "این تغییر وضعیت برای نوبت مجاز نیست.",
        "err_cancellation_deadline": "مهلت لغو این نوبت گذشته است.",
        "err_invalid_time": "زمان ارسال‌شده معتبر نیست.",
        "status_PENDING": "در انتظار تأیید",
        "status_CONFIRMED": "تأیید شده",
        "status_COMPLETED": "انجام شده",
        "status_NO_SHOW": "حاضر نشده",
        "status_CANCELLED_BY_CUSTOMER": "لغو شده توسط مشتری",
        "status_CANCELLED_BY_PROVIDER": "لغو شده توسط ارائه‌دهنده",
        "menu_services": "📋 سرویس‌ها",
        "menu_book": "📝 رزرو نوبت",
        "menu_my": "🗓 نوبت‌های من",
        "menu_cancel": "❌ لغو نوبت",
        "menu_settings": "⚙️ تنظیمات",
        "menu_help": "ℹ️ راهنما",
        "menu_back": "⬅️ بازگشت",
        "choose_language": "🌐 Please choose your language:\nلطفاً زبان خود را انتخاب کنید:",
        "language_en": "🇬🇧 English",
        "language_fa": "🇮🇷 فارسی",
        "welcome": (
            "<b>به ربات رزرو OmniBook خوش آمدید 👋</b>\n\n"
            "از منوی زیر سرویس‌ها را ببینید، نوبت رزرو کنید، نوبت‌های خود را "
            "ببینید یا نوبت فعال را لغو کنید."
        ),
        "settings_title": (
            "⚙️ <b>تنظیمات</b>\nزبان فعلی: <b>{language}</b>\n\n"
            "زبان خود را انتخاب کنید:"
        ),
        "services_title": "<b>سرویس‌های قابل رزرو</b>",
        "no_services_show": (
            "هنوز سرویس فعالی برای رزرو تعریف نشده است. ابتدا داده‌های نمونه را اجرا کنید."
        ),
        "no_services_book": (
            "سرویس فعالی برای رزرو پیدا نشد. ابتدا داده‌های نمونه پروژه را وارد کنید."
        ),
        "duration": "{minutes} دقیقه",
        "services_hint": "برای شروع رزرو، سرویس موردنظر را انتخاب کنید یا /book را بزنید.",
        "book_choose_service": "<b>کدام سرویس را می‌خواهید رزرو کنید؟</b>",
        "my_no_customer": (
            "هنوز مشتری‌ای به این گفتگو متصل نشده است. با /book یک نوبت رزرو کنید."
        ),
        "my_empty": "برای شما هنوز نوبتی ثبت نشده است. با /book شروع کنید.",
        "my_title": "<b>🗓 نوبت‌های شما</b>",
        "service_number": "سرویس #{id}",
        "my_item": (
            "• <b>#{id} — {title}</b>\n"
            "  زمان: {time}\n"
            "  وضعیت: {status}\n"
            "  مبلغ: {amount}\n"
            "  کد پیگیری: <code>{tracking_code}</code>\n"
            "  تاریخچه: /history {id}"
        ),
        "my_cancel_hint": "برای لغو نوبت از /cancel استفاده کنید.",
        "cancel_no_customer": (
            "نوبت فعالی برای این گفتگو پیدا نشد. ابتدا با /book نوبت بگیرید."
        ),
        "cancel_empty": "نوبت فعالی برای لغو وجود ندارد.",
        "cancel_title": "<b>کدام نوبت را می‌خواهید لغو کنید؟</b>",
        "cancel_item": "• #{id} — {title} — {time} — {status}",
        "cancel_button": "لغو #{id} ({time})",
        "default_service": "سرویس",
        "cancel_not_owned": "این نوبت متعلق به این گفتگو نیست.",
        "cancel_not_allowed": (
            "این نوبت در وضعیت «{status}» است و قابل لغو نیست."
        ),
        "cancel_success": (
            "<b>✅ نوبت #{id} لغو شد.</b>\n"
            "وضعیت جدید: {status}\n"
            "کد پیگیری: <code>{tracking_code}</code>\n"
            "تاریخچه: /history {id}"
        ),
        "history_not_owned": "تاریخچه این نوبت برای این گفتگو قابل نمایش نیست.",
        "history_empty": "تاریخچه‌ای برای این نوبت ثبت نشده است.",
        "history_title": "<b>📜 تاریخچه نوبت #{id}</b>",
        "history_event": "• مرحله {sequence} — {time} — {transition}",
        "history_reason": " — دلیل: {reason}",
        "history_usage": "شماره نوبت را به شکل /history 12 وارد کنید.",
        "booking_inactive": "این سرویس دیگر فعال نیست. لطفاً /services را دوباره بزنید.",
        "booking_service_summary": (
            "سرویس انتخاب‌شده: <b>{title}</b>\n"
            "مدت: {duration} — قیمت: {price}\n\n"
            "تاریخ را به شکل <code>YYYY-MM-DD</code> وارد کنید؛ "
            "مثلاً <code>{tomorrow}</code>.\n"
            "برای انصراف /start را بزنید."
        ),
        "slot_expired": "زمان انتخاب‌شده منقضی شده است؛ دوباره /book را بزنید.",
        "slot_invalid": "زمان انتخاب‌شده معتبر نیست؛ دوباره /book را بزنید.",
        "slot_selected": (
            "زمان انتخاب‌شده: <b>{time}</b>\n\n"
            "نام و شماره تلفن را در یک پیام با جداکننده | بفرستید؛\n"
            "مثلاً: <code>{example}</code>"
        ),
        "customer_example": "سارا محمدی | 09121234567",
        "date_invalid_format": (
            "قالب تاریخ درست نیست. لطفاً به شکل <code>YYYY-MM-DD</code> بفرستید."
        ),
        "date_invalid": "این تاریخ معتبر نیست. یک تاریخ دیگر بفرستید.",
        "date_no_slots": (
            "برای این روز زمان آزادی وجود ندارد. "
            "روز دیگری را به شکل <code>YYYY-MM-DD</code> بفرستید."
        ),
        "slots_title": (
            "<b>زمان‌های آزاد {day}</b> (به وقت {timezone}){count_note}\n"
            "یکی از زمان‌ها را انتخاب کنید:"
        ),
        "slots_count_note": "\n(نمایش {shown} زمان اول از {total} زمان آزاد)",
        "customer_format": (
            "لطفاً نام و شماره تلفن را با جداکننده | بفرستید؛ مثلاً:\n"
            "<code>{example}</code>"
        ),
        "name_too_long": "نام واردشده بیش از حد طولانی است.",
        "phone_invalid": "شماره تلفن معتبر نیست؛ فقط رقم وارد کنید (مثلاً 09121234567).",
        "default_customer_name": "مشتری",
        "booking_success": (
            "<b>✅ نوبت شما با موفقیت ثبت شد</b>\n\n"
            "• سرویس: <b>{title}</b>\n"
            "• زمان: <b>{time}</b>\n"
            "• مشتری: {customer} — {phone}\n"
            "• شماره نوبت: <b>#{id}</b>\n"
            "• کد پیگیری: <code>{tracking_code}</code>\n"
            "• وضعیت: {status}\n"
            "• مبلغ: {amount}\n\n"
            "برای مشاهده نوبت‌ها /my و برای لغو /cancel را بزنید."
        ),
        "help": (
            "<b>راهنمای ربات OmniBook</b>\n\n"
            "/start — منوی اصلی\n"
            "/services — مشاهده سرویس‌های فعال\n"
            "/book — رزرو نوبت جدید\n"
            "/my — مشاهده نوبت‌های این گفتگو\n"
            "/cancel — لغو نوبت فعال\n"
            "/history &lt;شماره نوبت&gt; — مشاهده تاریخچه تغییر وضعیت\n"
            "/settings — تغییر زبان\n"
            "/help — همین راهنما\n\n"
            "این ربات از طریق HTTP API به OmniBook Engine متصل است و داده‌ها را در "
            "جدول‌های Customers، CustomerPhones، Appointments، AppointmentLogs و Services "
            "ثبت و خوانده می‌کند."
        ),
    },
}


def translate(lang: str, key: str, **values: object) -> str:
    table = TEXTS.get(lang, TEXTS[DEFAULT_LANGUAGE])
    template = table.get(key)
    if template is None:
        template = TEXTS[DEFAULT_LANGUAGE].get(key, key)
    if values:
        return template.format(**values)
    return template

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
        settings_file: str = "",
    ) -> None:
        self.engine = engine
        self.telegram = telegram
        self.tenant_id = tenant_id
        self.tz = ZoneInfo(timezone_name)
        self.allowed_user_ids = set(allowed_user_ids or ())
        self.rate_limit_requests = max(1, int(rate_limit_requests))
        self.rate_limit_window = max(1.0, float(rate_limit_window))
        self.settings_file = settings_file.strip()
        self.chat_languages: dict[int, str] = {}
        self._load_languages()
        self.chat_customers: dict[str, list[int]] = {}
        self._recent_requests: dict[int, deque[float]] = {}

    # ------------------------------------------------------- language settings
    def _load_languages(self) -> None:
        path = self.settings_file
        if not path:
            return
        try:
            with open(path, encoding="utf-8") as handle:
                payload = json.load(handle)
        except FileNotFoundError:
            return
        except (OSError, ValueError, TypeError) as error:
            log(f"Could not load bot settings: {type(error).__name__}")
            return
        raw = payload.get("languages") if isinstance(payload, dict) else None
        if not isinstance(raw, dict):
            return
        for key, value in raw.items():
            try:
                chat_id = int(key)
            except (TypeError, ValueError):
                continue
            if value in SUPPORTED_LANGUAGES:
                self.chat_languages[chat_id] = str(value)
        while len(self.chat_languages) > MAX_CHAT_LANGUAGES:
            self.chat_languages.pop(next(iter(self.chat_languages)))

    def _save_languages(self) -> None:
        path = self.settings_file
        if not path:
            return
        directory = os.path.dirname(os.path.abspath(path))
        temp_path = f"{path}.tmp"
        try:
            os.makedirs(directory, exist_ok=True)
            with open(temp_path, "w", encoding="utf-8") as handle:
                json.dump(
                    {
                        "languages": {
                            str(chat_id): language
                            for chat_id, language in self.chat_languages.items()
                        }
                    },
                    handle,
                    ensure_ascii=False,
                    sort_keys=True,
                )
            os.replace(temp_path, path)
        except OSError as error:
            log(f"Could not save bot settings: {type(error).__name__}")
            try:
                os.remove(temp_path)
            except OSError:
                pass

    def saved_language(self, chat_id: int) -> str | None:
        return self.chat_languages.get(chat_id)

    def language(self, chat_id: int) -> str:
        return self.chat_languages.get(chat_id, DEFAULT_LANGUAGE)

    def set_language(self, chat_id: int, language: str) -> None:
        if language not in SUPPORTED_LANGUAGES:
            return
        if self.chat_languages.get(chat_id) == language:
            return
        if chat_id not in self.chat_languages and len(self.chat_languages) >= MAX_CHAT_LANGUAGES:
            self.chat_languages.pop(next(iter(self.chat_languages)))
        self.chat_languages[chat_id] = language
        self._save_languages()

    def t(self, chat_id: int, key: str, **values: object) -> str:
        return translate(self.language(chat_id), key, **values)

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

    def status_label(self, status: str, language: str = DEFAULT_LANGUAGE) -> str:
        key = f"status_{status}"
        table = TEXTS.get(language, TEXTS[DEFAULT_LANGUAGE])
        return table.get(key) or TEXTS[DEFAULT_LANGUAGE].get(key, status)

    def error_text(self, error: ApiError, language: str = DEFAULT_LANGUAGE) -> str:
        if error.status == 429:
            return translate(language, "rate_limited")
        if error.status == 0:
            return translate(language, "err_network")
        if error.status in (401, 403):
            return translate(language, "err_auth")
        key = ERROR_KEYS.get(error.message)
        if key:
            return translate(language, key)
        return translate(language, "err_generic", message=escape(error.message))

    def main_menu(self, chat_id: int) -> dict:
        return inline(
            [
                [(self.t(chat_id, "menu_services"), "m|services")],
                [(self.t(chat_id, "menu_book"), "m|book")],
                [(self.t(chat_id, "menu_my"), "m|my")],
                [(self.t(chat_id, "menu_cancel"), "m|cancel")],
                [
                    (self.t(chat_id, "menu_settings"), "m|settings"),
                    (self.t(chat_id, "menu_help"), "m|help"),
                ],
            ]
        )

    def show_language_picker(self, chat_id: int) -> None:
        self.telegram.send_message(
            chat_id,
            translate(DEFAULT_LANGUAGE, "choose_language"),
            inline(
                [
                    [
                        (TEXTS["en"]["language_en"], "lang|en"),
                        (TEXTS["fa"]["language_fa"], "lang|fa"),
                    ]
                ]
            ),
        )

    def show_settings(self, chat_id: int) -> None:
        language = self.language(chat_id)
        english_label = TEXTS["en"]["language_en"]
        persian_label = TEXTS["fa"]["language_fa"]
        if language == "en":
            english_label = f"{english_label} ✅"
        else:
            persian_label = f"{persian_label} ✅"
        self.telegram.send_message(
            chat_id,
            self.t(chat_id, "settings_title", language=LANGUAGE_NAMES[language]),
            inline(
                [
                    [(english_label, "lang|en"), (persian_label, "lang|fa")],
                    [(self.t(chat_id, "menu_back"), "m|menu")],
                ]
            ),
        )

    def send_welcome(self, chat_id: int) -> None:
        self.telegram.send_message(chat_id, self.t(chat_id, "welcome"), self.main_menu(chat_id))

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

    def service_rows(
        self, chat_id: int, services: list[dict], pair_by_service: dict[int, dict]
    ) -> list[list[tuple[str, str]]]:
        rows: list[list[tuple[str, str]]] = []
        for service in services:
            pair = pair_by_service.get(service["id"])
            if not pair:
                continue
            duration = self.t(chat_id, "duration", minutes=service["duration_minutes"])
            label = (
                f"{service['title']} — {duration} — "
                f"{self.money(service.get('base_price'), service.get('currency'))}"
            )
            rows.append([(label[:60], f"svc|{pair['id']}|{service['id']}")])
        return rows

    def show_services(self, chat_id: int) -> None:
        try:
            services, _, pair_by_service = self.catalog()
        except ApiError as error:
            self.telegram.send_message(
                chat_id, self.error_text(error, self.language(chat_id))
            )
            return
        rows = self.service_rows(chat_id, services, pair_by_service)
        if not rows:
            self.telegram.send_message(chat_id, self.t(chat_id, "no_services_show"))
            return
        lines = [self.t(chat_id, "services_title"), ""]
        for service in services:
            if service["id"] not in pair_by_service:
                continue
            description = service.get("description")
            duration = self.t(chat_id, "duration", minutes=service["duration_minutes"])
            lines.append(
                f"• <b>{escape(service['title'])}</b> — {duration} — "
                f"{escape(self.money(service.get('base_price'), service.get('currency')))}"
            )
            if description:
                lines.append(f"  {escape(description)}")
        lines.append("")
        lines.append(self.t(chat_id, "services_hint"))
        self.telegram.send_message(chat_id, "\n".join(lines), inline(rows))

    def show_book_menu(self, chat_id: int) -> None:
        CHAT_STATE.pop(chat_id, None)
        try:
            services, _, pair_by_service = self.catalog()
        except ApiError as error:
            self.telegram.send_message(
                chat_id, self.error_text(error, self.language(chat_id))
            )
            return
        rows = self.service_rows(chat_id, services, pair_by_service)
        if not rows:
            self.telegram.send_message(chat_id, self.t(chat_id, "no_services_book"))
            return
        self.telegram.send_message(
            chat_id,
            self.t(chat_id, "book_choose_service"),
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
        first_name = parts[0] if parts else self.t(chat_id, "default_customer_name")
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
        language = self.language(chat_id)
        try:
            customer_ids = self.chat_customer_ids(chat_id)
            if not customer_ids:
                self.telegram.send_message(chat_id, self.t(chat_id, "my_no_customer"))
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
                self.telegram.send_message(chat_id, self.t(chat_id, "my_empty"))
                return
            lines = [self.t(chat_id, "my_title"), ""]
            for item in mine[:10]:
                pair_id = item.get("resource_service_id")
                service = pair_service.get(pair_id)
                service_title = (
                    service["title"]
                    if service
                    else self.t(chat_id, "service_number", id=pair_id)
                )
                lines.append(
                    self.t(
                        chat_id,
                        "my_item",
                        id=item["id"],
                        title=escape(service_title),
                        time=escape(self.local_time(item["start_at"])),
                        status=escape(self.status_label(item["status"], language)),
                        amount=escape(
                            self.money(
                                item.get("amount_at_booking"), item.get("currency")
                            )
                        ),
                        tracking_code=escape(item["tracking_code"]),
                    )
                )
            lines.append("")
            lines.append(self.t(chat_id, "my_cancel_hint"))
            self.telegram.send_message(chat_id, "\n".join(lines))
        except ApiError as error:
            self.telegram.send_message(chat_id, self.error_text(error, language))

    def show_cancel_menu(self, chat_id: int) -> None:
        language = self.language(chat_id)
        try:
            customer_ids = self.chat_customer_ids(chat_id)
            if not customer_ids:
                self.telegram.send_message(chat_id, self.t(chat_id, "cancel_no_customer"))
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
                self.telegram.send_message(chat_id, self.t(chat_id, "cancel_empty"))
                return
            rows: list[list[tuple[str, str]]] = []
            lines = [self.t(chat_id, "cancel_title"), ""]
            for item in active:
                link = pair_by_service.get(item.get("resource_service_id"))
                service = service_by_id.get(link.get("service_id")) if link else None
                title = service["title"] if service else self.t(chat_id, "default_service")
                local_time = self.local_time(item["start_at"])
                lines.append(
                    self.t(
                        chat_id,
                        "cancel_item",
                        id=item["id"],
                        title=escape(title),
                        time=escape(local_time),
                        status=escape(self.status_label(item["status"], language)),
                    )
                )
                button = self.t(
                    chat_id, "cancel_button", id=item["id"], time=local_time
                )[:60]
                rows.append([(button, f"cx|{item['id']}")])
            self.telegram.send_message(chat_id, "\n".join(lines), inline(rows))
        except ApiError as error:
            self.telegram.send_message(chat_id, self.error_text(error, language))

    def show_history(self, chat_id: int, appointment_id: int) -> None:
        language = self.language(chat_id)
        try:
            customer_ids = self.chat_customer_ids(chat_id)
            appointment = self.engine.call("GET", f"/v1/appointments/{appointment_id}")
            if appointment.get("customer_id") not in customer_ids:
                self.telegram.send_message(chat_id, self.t(chat_id, "history_not_owned"))
                return
            events = self.engine.call("GET", f"/v1/appointments/{appointment_id}/events?limit=100")
            if not isinstance(events, list) or not events:
                self.telegram.send_message(chat_id, self.t(chat_id, "history_empty"))
                return
            lines = [self.t(chat_id, "history_title", id=appointment_id), ""]
            for event in events:
                previous = event.get("from_status")
                transition = (
                    f"{self.status_label(previous, language)} → " if previous else ""
                ) + self.status_label(event.get("to_status", ""), language)
                line = self.t(
                    chat_id,
                    "history_event",
                    sequence=event.get("sequence_no"),
                    time=escape(self.local_time(event.get("changed_at", ""))),
                    transition=escape(transition),
                )
                if event.get("reason"):
                    line += self.t(
                        chat_id, "history_reason", reason=escape(event["reason"])
                    )
                lines.append(line)
            self.telegram.send_message(chat_id, "\n".join(lines))
        except ApiError as error:
            self.telegram.send_message(chat_id, self.error_text(error, language))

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
        language = self.language(chat_id)
        if chat.get("type") != "private":
            self.telegram.answer_callback(callback_id, translate(language, "private_only"))
            return
        if not self._is_allowed(chat_id):
            self.telegram.answer_callback(callback_id, translate(language, "not_allowed"))
            return
        if not self._allow_request(chat_id):
            self.telegram.answer_callback(callback_id, translate(language, "rate_limited"))
            return
        self.telegram.answer_callback(callback_id)
        parts = data.split("|") if data else []
        try:
            if len(parts) == 2 and parts[0] == "lang" and parts[1] in SUPPORTED_LANGUAGES:
                self.set_language(chat_id, parts[1])
                message_id = message.get("message_id")
                if message_id:
                    self.telegram.edit_reply_markup(chat_id, int(message_id))
                self.send_welcome(chat_id)
            elif data == "m|services":
                self.show_services(chat_id)
            elif data == "m|book":
                self.show_book_menu(chat_id)
            elif data == "m|my":
                self.show_my_appointments(chat_id)
            elif data == "m|cancel":
                self.show_cancel_menu(chat_id)
            elif data == "m|settings":
                self.show_settings(chat_id)
            elif data == "m|menu":
                if self.saved_language(chat_id) is None:
                    self.show_language_picker(chat_id)
                else:
                    self.send_welcome(chat_id)
            elif data == "m|help":
                self.send_help(chat_id)
            elif len(parts) == 3 and parts[0] == "svc":
                self.start_booking(chat_id, int(parts[1]), int(parts[2]))
            elif len(parts) == 2 and parts[0] == "tm":
                self.choose_slot(chat_id, int(parts[1]))
            elif len(parts) == 2 and parts[0] == "cx":
                self.cancel_appointment(chat_id, int(parts[1]), message.get("message_id"))
            else:
                self.telegram.send_message(chat_id, self.t(chat_id, "stale_button"))
        except (ValueError, KeyError):
            self.telegram.send_message(chat_id, self.t(chat_id, "invalid_request"))
        except ApiError as error:
            self.telegram.send_message(chat_id, self.error_text(error, self.language(chat_id)))
        except Exception as error:  # keep the polling loop alive
            log(f"Callback handler failure: {type(error).__name__}")
            self.telegram.send_message(chat_id, self.t(chat_id, "unexpected_error"))

    def start_booking(self, chat_id: int, pair_id: int, service_id: int) -> None:
        services, _, pair_by_service = self.catalog()
        service = next((item for item in services if item["id"] == service_id), None)
        pair = pair_by_service.get(service_id)
        if service is None or pair is None or int(pair["id"]) != pair_id:
            self.telegram.send_message(chat_id, self.t(chat_id, "booking_inactive"))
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
        duration = self.t(chat_id, "duration", minutes=service["duration_minutes"])
        self.telegram.send_message(
            chat_id,
            self.t(
                chat_id,
                "booking_service_summary",
                title=escape(service["title"]),
                duration=duration,
                price=escape(
                    self.money(service.get("base_price"), service.get("currency"))
                ),
                tomorrow=tomorrow.isoformat(),
            ),
        )

    def choose_slot(self, chat_id: int, index: int) -> None:
        state = self._get_state(chat_id)
        if not state or state.get("mode") != "awaiting_slot":
            self.telegram.send_message(chat_id, self.t(chat_id, "slot_expired"))
            return
        slots = state.get("slots") or []
        if index < 0 or index >= len(slots):
            self.telegram.send_message(chat_id, self.t(chat_id, "slot_invalid"))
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
            self.t(
                chat_id,
                "slot_selected",
                time=escape(self.local_time(start_iso)),
                example=escape(self.t(chat_id, "customer_example")),
            ),
        )

    # ------------------------------------------------------------------ messages
    def send_help(self, chat_id: int) -> None:
        self.telegram.send_message(
            chat_id,
            self.t(chat_id, "help"),
            self.main_menu(chat_id),
        )

    def on_message(self, message: dict) -> None:
        chat = message.get("chat") or {}
        chat_id = chat.get("id")
        text = (message.get("text") or "").strip()
        if chat_id is None or not text:
            return
        chat_id = int(chat_id)
        language = self.language(chat_id)
        if chat.get("type") != "private":
            self.telegram.send_message(
                chat_id, translate(language, "private_only")
            )
            return
        if not self._is_allowed(chat_id):
            self.telegram.send_message(chat_id, translate(language, "not_allowed"))
            return
        if not self._allow_request(chat_id):
            self.telegram.send_message(chat_id, translate(language, "rate_limited"))
            return
        raw_command = text.split()[0] if text.startswith("/") else ""
        command = raw_command.split("@", 1)[0].lower() if raw_command else ""

        try:
            if command in ("/start", "/help"):
                CHAT_STATE.pop(chat_id, None)
                if command == "/start":
                    if self.saved_language(chat_id) is None:
                        self.show_language_picker(chat_id)
                    else:
                        self.send_welcome(chat_id)
                else:
                    self.send_help(chat_id)
                return
            if command in ("/settings", "/language"):
                CHAT_STATE.pop(chat_id, None)
                self.show_settings(chat_id)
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
                    self.telegram.send_message(
                        chat_id, self.t(chat_id, "history_usage")
                    )
                    return
                self.show_history(chat_id, int(normalize_digits(parts[1])))
                return

            state = self._get_state(chat_id)
            if state is None:
                self.telegram.send_message(
                    chat_id,
                    self.t(chat_id, "unknown_command"),
                    self.main_menu(chat_id),
                )
                return
            mode = state.get("mode")
            if mode == "awaiting_date":
                self.handle_date(chat_id, state, text)
            elif mode == "awaiting_customer":
                self.handle_customer_details(chat_id, state, text)
            else:
                self.telegram.send_message(chat_id, self.t(chat_id, "use_buttons"))
        except ApiError as error:
            self.telegram.send_message(
                chat_id, self.error_text(error, self.language(chat_id))
            )
        except Exception as error:
            log(f"Message handler failure: {type(error).__name__}")
            self.telegram.send_message(
                chat_id, self.t(chat_id, "unexpected_error")
            )

    def handle_date(self, chat_id: int, state: dict, text: str) -> None:
        normalized = normalize_digits(text).strip().replace("/", "-").replace(".", "-")
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", normalized):
            self.telegram.send_message(chat_id, self.t(chat_id, "date_invalid_format"))
            return
        try:
            day = date.fromisoformat(normalized)
        except ValueError:
            self.telegram.send_message(chat_id, self.t(chat_id, "date_invalid"))
            return
        slots = self.engine.availability(int(state["pair_id"]), day)
        if not slots:
            self.telegram.send_message(chat_id, self.t(chat_id, "date_no_slots"))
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
        count_note = ""
        if len(slots) > len(shown):
            count_note = self.t(
                chat_id,
                "slots_count_note",
                shown=len(shown),
                total=len(slots),
            )
        self.telegram.send_message(
            chat_id,
            self.t(
                chat_id,
                "slots_title",
                day=day.isoformat(),
                timezone=escape(str(self.tz)),
                count_note=count_note,
            ),
            inline(rows),
        )

    def handle_customer_details(self, chat_id: int, state: dict, text: str) -> None:
        parts = [part.strip() for part in re.split(r"[|\n]", text, maxsplit=1)]
        if len(parts) != 2 or not parts[0] or not parts[1]:
            self.telegram.send_message(
                chat_id,
                self.t(
                    chat_id,
                    "customer_format",
                    example=escape(self.t(chat_id, "customer_example")),
                ),
            )
            return
        full_name, raw_phone = parts
        full_name = full_name.strip()
        if len(full_name) > 100:
            self.telegram.send_message(chat_id, self.t(chat_id, "name_too_long"))
            return
        phone = normalize_digits(raw_phone).strip()
        if not re.fullmatch(r"\+?\d{5,20}", phone):
            self.telegram.send_message(chat_id, self.t(chat_id, "phone_invalid"))
            return
        language = self.language(chat_id)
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
            self.telegram.send_message(
                chat_id,
                self.error_text(error, self.language(chat_id)),
                self.main_menu(chat_id),
            )
            return
        CHAT_STATE.pop(chat_id, None)
        self.telegram.send_message(
            chat_id,
            self.t(
                chat_id,
                "booking_success",
                title=escape(state["service_title"]),
                time=escape(self.local_time(appointment["start_at"])),
                customer=escape(full_name),
                phone=escape(phone),
                id=appointment["id"],
                tracking_code=escape(appointment["tracking_code"]),
                status=escape(self.status_label(appointment["status"], language)),
                amount=escape(
                    self.money(
                        appointment.get("amount_at_booking"),
                        appointment.get("currency"),
                    )
                ),
            ),
            self.main_menu(chat_id),
        )

    def cancel_appointment(self, chat_id: int, appointment_id: int, message_id: int | None) -> None:
        language = self.language(chat_id)
        customer_ids = self.chat_customer_ids(chat_id)
        appointment = self.engine.call("GET", f"/v1/appointments/{appointment_id}")
        if appointment.get("customer_id") not in customer_ids:
            self.telegram.send_message(chat_id, self.t(chat_id, "cancel_not_owned"))
            return
        if appointment.get("status") not in ("PENDING", "CONFIRMED"):
            self.telegram.send_message(
                chat_id,
                self.t(
                    chat_id,
                    "cancel_not_allowed",
                    status=escape(
                        self.status_label(appointment.get("status", ""), language)
                    ),
                ),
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
            self.t(
                chat_id,
                "cancel_success",
                id=appointment_id,
                status=escape(self.status_label(updated["status"], language)),
                tracking_code=escape(updated["tracking_code"]),
            ),
            self.main_menu(chat_id),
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
        settings_file=os.environ.get("BOT_SETTINGS_FILE", ""),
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
