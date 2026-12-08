# Telegram-сповіщення про графіки ДТЕК КРЕМ

Проєкт перевіряє офіційну сторінку ДТЕК КРЕМ, порівнює 48 півгодинних слотів для сьогоднішньої й завтрашньої дати та надсилає зміни в Telegram.

## Локальний запуск

```bash
python -m pip install -r requirements.txt
python -m playwright install chromium
python -m src.outage_monitor --queue GPV4.1 --date 2026-12-08 --dry-run
python -m unittest discover -s tests -v
```

Для Telegram-повідомлення задайте змінні в тому самому терміналі:

```bash
export TELEGRAM_BOT_TOKEN="токен-від-BotFather"
export TELEGRAM_CHANNEL_ID="числовий-ID-каналу"
python -m src.outage_monitor --queue GPV4.1 --date 2026-12-08 --notify
```

## GitHub Actions secrets

Додайте у `Settings → Secrets and variables → Actions`:

- `TELEGRAM_BOT_TOKEN`
- `TELEGRAM_CHANNEL_ID` — числовий ID каналу або public username каналу, наприклад `-1001234567890` або `@my_channel`

Додайте бота до каналу як адміністратора з правом публікувати повідомлення. Для приватного каналу використовуйте числовий ID каналу. Користувачі не реєструються в коді: підписка й відписка керуються самими Telegram-каналами.

У публічному репозиторії не зберігайте жодного токена або chat_id.
