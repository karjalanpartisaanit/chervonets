import asyncio
import json
import os
import sys
from datetime import datetime, timedelta
from aiogram import Bot, Dispatcher, types, F
from aiogram.types import WebAppInfo, InlineKeyboardMarkup, InlineKeyboardButton, LabeledPrice, PreCheckoutQuery

# ===== НАСТРОЙКИ (секреты берутся из переменных окружения GitHub) =====
BOT_TOKEN = os.environ.get("BOT_TOKEN")
WEB_APP_URL = os.environ.get("WEB_APP_URL", "https://karjalanpartisaanit.github.io/chervonets/")
TRIAL_DAYS = 10
PRICE_STARS = 100
PROMO_CODE = "HALYAVA"
DATA_FILE = "data.json"

if not BOT_TOKEN:
    print("ERROR: BOT_TOKEN secret is not set!")
    sys.exit(1)

# ===== РАБОТА С ДАННЫМИ (JSON вместо SQLite для простоты) =====
def load_data():
    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {"users": {}, "last_update_id": 0}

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

    # Регистрируем хендлеры (упрощённая версия)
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
        access = has_access(user)
        status = "✅ Доступ активен" if access else "⏰ Пробный период закончился"
        
        keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="📊 Открыть учёт", web_app=WebAppInfo(url=WEB_APP_URL))],
            [InlineKeyboardButton(text=f"💫 Оплатить ({PRICE_STARS} Stars)", callback_data="pay")]
        ])
        await message.answer(f"Статус: {status}", reply_markup=keyboard)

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
            await message.answer("✅ Промокод активирован!")

    # ===== РУЧНОЙ ОПРОС (вместо start_polling) =====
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
    access = has_access(user)
    
    # Считаем, сколько дней осталось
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
    import os
token = os.environ.get("BOT_TOKEN")
print(f"Token length: {len(token) if token else 0}")
print(f"Has spaces: {' ' in token if token else 'N/A'}")
