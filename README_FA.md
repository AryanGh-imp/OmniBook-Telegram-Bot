<p align="center">
  <img src="engine/docs/assets/logo.png" alt="OmniBook Engine" width="360">
</p>

# نمونهٔ اتصال OmniBook Engine به تلگرام

> **فقط یک نمونهٔ کوچک و آزمایشی.** این مخزن نشان می‌دهد پروژهٔ اصلی
> [OmniBook Engine](https://github.com/AryanGh-imp/OmniBook-Engine) چگونه می‌تواند به تلگرام متصل
> شود. این نمونه برای استقرار صنعتی در مقیاس عملی مناسب نیست و امنیت و پایداری داده‌ها در این
> تست نمونه **تضمین نمی‌شود**.

کد ربات در [`bot/`](bot/) قرار دارد و فقط از طریق HTTP API نسخهٔ `/v1` با Engine کار می‌کند. این
مخزن نسخهٔ اصلی پروژه نیست. مستندات معماری، API و استقرار Engine در
[مخزن اصلی](https://github.com/AryanGh-imp/OmniBook-Engine) قرار دارد (فعلاً خصوصی است و بعداً
عمومی می‌شود). برای اجرای محلی، یک اسنپ‌شات از سورس Engine در [`engine/`](engine/) گذاشته شده
است.

## راه‌اندازی سریع

پیش‌نیاز: Docker (با Docker Compose نسخهٔ 2.24.4 یا بالاتر) و توکن ربات از
[@BotFather](https://t.me/BotFather).

**ویندوز:** روی `Start-Bot.cmd` دوبار کلیک کنید (یا `./Start-Bot.ps1` را اجرا کنید).

**لینوکس / مک (Bash):**

```bash
chmod +x start-bot.sh stop-bot.sh
./start-bot.sh
```

اسکریپت ایمیج Engine را می‌سازد، رمزهای موقت تولید می‌کند، پایگاه‌داده، Migrationها، API،
پروکسی، داده‌های نمونه و ربات را اجرا می‌کند و اطلاعات ورود محلی را نمایش می‌دهد. سپس در تلگرام
گفتگوی خصوصی با ربات را باز کنید و `/start` بفرستید. توقف با `Stop-Bot.cmd` یا `./stop-bot.sh`.
جزئیات بیشتر در [`docs/setup.md`](docs/setup.md) آمده است.

رابط ربات **دوزبانه (پیش‌فرض انگلیسی، و فارسی)** است. در اولین `/start` زبان از کاربر پرسیده
می‌شود و بعداً از طریق **تنظیمات** یا `/settings` قابل تغییر است.

دستورات ربات: `/start`، `/services`، `/book`، `/my`، `/cancel`، `/history <appointment-id>`،
`/settings`.

## مستندات

- [راه‌اندازی و عملیات](docs/setup.md)
- [معماری نمونه](docs/architecture.md)
- [امنیت](docs/security.md) و [سیاست امنیتی](SECURITY.md)
- [رهنمود اتصال به تلگرام](docs/telegram-integration.md)
- [English](README.md)

Engine (مخزن اصلی): [مخزن](https://github.com/AryanGh-imp/OmniBook-Engine) ·
[معماری](https://github.com/AryanGh-imp/OmniBook-Engine/blob/main/docs/architecture.md) ·
[API](https://github.com/AryanGh-imp/OmniBook-Engine/blob/main/docs/api.md) ·
[استقرار](https://github.com/AryanGh-imp/OmniBook-Engine/blob/main/docs/deployment.md)

## مجوز

MIT — فایل [LICENSE](LICENSE).
