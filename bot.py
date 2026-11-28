import asyncio
import json
import os
import sys
import csv
import io
from datetime import datetime, timedelta
from aiogram import Bot, Dispatcher, types, F
from aiogram.types import WebAppInfo, InlineKeyboardMarkup, InlineKeyboardButton, LabeledPrice, PreCheckoutQuery, BufferedInputFile

# ===== НАСТРОЙКИ =====
BOT_TOKEN = os.environ.get("BOT_TOKEN")
WEB_APP_URL = os.environ.get("WEB_APP_URL", "https://karjalanpartisaanit.github.io/chervonets/")
TRIAL_DAYS = 10
PRICE_STARS = 100
PROMO_CODE = "HALYAVA"
DATA_FILE = "data.json"

if not BOT_TOKEN:
    print("ERROR: BOT_TOKEN secret is not set!")
    sys.exit(1)

# ===== РАБОТА С ДАННЫМИ =====
def load_data():
    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {"users": {}, "records": {}, "last_update_id": 0}

def save_data(data):
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

# ===== ЛОГИКА ДОСТУПА =====
def has_access(user):
    if user.get("promo"):
        return True
    if user.get("paid_until"):
        paid_until = datetime.fromisoformat(user["paid_until"])
        if paid_until > datetime.now():
            return True
    reg_date = datetime.fromisoformat(user["registered_at"])
    if (datetime.now() - reg_date).days < TRIAL_DAYS:
        return True
    return False

# ===== ОСНОВНАЯ ФУНКЦИЯ =====
async def main():
    bot = Bot(token=BOT_TOKEN)
    dp = Dispatcher()
    data = load_data()

    @dp.message(F.text == "/start")
    async def start(message: types.Message):
        uid = str(message.from_user.id)
        if uid not in data["users"]:
            data["users"][uid] = {
                "registered_at": datetime.now().isoformat(),
                "paid_until": None,
                "promo": False
            }
            save_data(data)

        user = data["users"][uid]

        if user.get("promo"):
            status_text = "✅ У вас пожизненный доступ (промокод)."
        elif user.get("paid_until") and datetime.fromisoformat(user["paid_until"]) > datetime.now():
            days_left = (datetime.fromisoformat(user["paid_until"]) - datetime.now()).days
            status_text = f"✅ Подписка активна. Осталось {days_left} дн."
        else:
            reg_date = datetime.fromisoformat(user["registered_at"])
            days_passed = (datetime.now() - reg_date).days
            days_left = TRIAL_DAYS - days_passed
            if days_left > 0:
                status_text = f"🎁 Пробный период: осталось {days_left} дн. из {TRIAL_DAYS}."
            else:
                status_text = "⏰ Пробный период закончился. Оформите подписку или введите промокод."

        keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="📊 Открыть учёт", web_app=WebAppInfo(url=WEB_APP_URL))],
            [InlineKeyboardButton(text=f"💫 Оплатить ({PRICE_STARS} Stars/мес)", callback_data="pay")]
        ])

        await message.answer(
            f"{status_text}\n\n"
            f"После окончания пробного периода доступ к добавлению записей будет закрыт. "
            f"Вы можете оплатить подписку за {PRICE_STARS} Stars или ввести промокод.",
            reply_markup=keyboard
        )

    @dp.callback_query(F.data == "pay")
    async def pay(callback: types.CallbackQuery):
        await bot.send_invoice(
            chat_id=callback.from_user.id,
            title="Доступ к учёту",
            description="Подписка на 30 дней",
            payload="sub_30",
            currency="XTR",
            prices=[LabeledPrice(label="Подписка", amount=PRICE_STARS)]
        )
        await callback.answer()

    @dp.pre_checkout_query()
    async def pre_checkout(query: PreCheckoutQuery):
        await query.answer(ok=True)

    @dp.message(F.successful_payment)
    async def payment(message: types.Message):
        uid = str(message.from_user.id)
        user = data["users"].get(uid)
        if user:
            now = datetime.now()
            if user["paid_until"]:
                start_date = max(now, datetime.fromisoformat(user["paid_until"]))
            else:
                start_date = now
            user["paid_until"] = (start_date + timedelta(days=30)).isoformat()
            save_data(data)
            await message.answer("✅ Оплата получена! Доступ продлён.")

    @dp.message(F.text.upper() == PROMO_CODE)
    async def promo(message: types.Message):
        uid = str(message.from_user.id)
        user = data["users"].get(uid)
        if user:
            user["promo"] = True
            save_data(data)
            await message.answer("✅ Промокод активирован! Доступ открыт навсегда.")

    # ===== НОВОЕ: Приём данных из Mini App =====
    @dp.message(F.web_app_data)
    async def web_app_data(message: types.Message):
        uid = str(message.from_user.id)
        if uid not in data["users"]:
            await message.answer("Сначала отправьте /start")
            return
        try:
            payload = json.loads(message.web_app_data.data)
            action = payload.get("action")

            if action == "promo":
                code = payload.get("code", "").upper()
                if code == PROMO_CODE:
                    data["users"][uid]["promo"] = True
                    save_data(data)
                    await message.answer("✅ Промокод активирован! Доступ открыт навсегда.")
                else:
                    await message.answer("❌ Неверный промокод.")

            elif action == "save_record":
                record = payload.get("record")
                if record:
                    if uid not in data["records"]:
                        data["records"][uid] = []
                    data["records"][uid].append(record)
                    save_data(data)
                    # Не отвечаем, чтобы не спамить

            elif action == "delete_record":
                record_id = payload.get("record_id")
                if record_id and uid in data["records"]:
                    data["records"][uid] = [r for r in data["records"][uid] if r["id"] != record_id]
                    save_data(data)

            elif action == "get_records":
                records = data["records"].get(uid, [])
                # Отправляем данные обратно в Mini App через сообщение
                # Mini App прочитает это через Telegram.WebApp.sendData? Нет, так нельзя.
                # Вместо этого используем inline-кнопку или просто сохраняем в data.json
                # и Mini App запрашивает при следующем открытии.
                await message.answer(f"У вас {len(records)} записей. Данные сохранены на сервере.")

        except Exception as e:
            await message.answer(f"Ошибка обработки данных: {e}")

    # ===== НОВОЕ: Экспорт в CSV =====
    @dp.message(F.text == "/export")
    async def export_csv(message: types.Message):
        uid = str(message.from_user.id)
        records = data["records"].get(uid, [])
        if not records:
            await message.answer("Нет записей для экспорта.")
            return

        output = io.StringIO()
        writer = csv.writer(output, delimiter=';')
        writer.writerow(["Дата", "Тип", "Категория", "Сумма", "Комментарий"])
        for r in records:
            d = datetime.fromisoformat(r["date"]).strftime("%d.%m.%Y")
            writer.writerow([d, r["type"], r["category"], r["amount"], r.get("comment", "")])

        csv_bytes = output.getvalue().encode('utf-8-sig')
        file = BufferedInputFile(csv_bytes, filename=f"records_{datetime.now().strftime('%Y%m%d')}.csv")
        await message.answer_document(file, caption="Ваши записи в CSV")

    # ===== Ручной опрос =====
    try:
        updates = await bot.get_updates(
            offset=data["last_update_id"] + 1,
            timeout=5,
            limit=100
        )
        for update in updates:
            await dp.feed_update(bot, update)
            data["last_update_id"] = update.update_id
            save_data(data)
    except Exception as e:
        print(f"Polling error: {e}")
    finally:
        await bot.session.close()

if __name__ == "__main__":
    asyncio.run(main())
