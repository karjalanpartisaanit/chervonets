import asyncio
import sqlite3
from datetime import datetime, timedelta
from aiogram import Bot, Dispatcher, types, F
from aiogram.types import WebAppInfo, InlineKeyboardMarkup, InlineKeyboardButton, LabeledPrice, PreCheckoutQuery
from aiogram.filters import CommandStart

# ===== НАСТРОЙКИ =====
BOT_TOKEN = "ВАШ_ТОКЕН"
WEB_APP_URL = "https://karjalanpartisaanit.github.io/chervonets/"
TRIAL_DAYS = 10
PRICE_STARS = 100  # Цена в Stars за месяц
PROMO_CODE = "HALYAVA"

# ===== БАЗА ДАННЫХ =====
conn = sqlite3.connect('users.db')
cursor = conn.cursor()

# Таблица пользователей
cursor.execute('''CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY,
    registered_at TEXT,
    paid_until TEXT,
    promo_activated INTEGER DEFAULT 0
)''')

# Таблица записей (доходы/расходы)
cursor.execute('''CREATE TABLE IF NOT EXISTS records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    type TEXT,
    amount REAL,
    category TEXT,
    lead TEXT,
    date TEXT,
    created_at TEXT
)''')

conn.commit()

def get_user(user_id):
    cursor.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
    row = cursor.fetchone()
    if row:
        return {"user_id": row[0], "registered_at": row[1], "paid_until": row[2], "promo": row[3]}
    return None

def create_user(user_id):
    now = datetime.now().isoformat()
    cursor.execute("INSERT INTO users (user_id, registered_at) VALUES (?, ?)", (user_id, now))
    conn.commit()
    return {"user_id": user_id, "registered_at": now, "paid_until": None, "promo": 0}

def has_access(user):
    if user["promo"] == 1:
        return True
    if user["paid_until"]:
        paid_until = datetime.fromisoformat(user["paid_until"])
        if paid_until > datetime.now():
            return True
    reg_date = datetime.fromisoformat(user["registered_at"])
    if (datetime.now() - reg_date).days < TRIAL_DAYS:
        return True
    return False

def is_premium(user):
    """Премиум = оплачен или промокод (пробный период не считается премиумом)"""
    if user["promo"] == 1:
        return True
    if user["paid_until"]:
        paid_until = datetime.fromisoformat(user["paid_until"])
        if paid_until > datetime.now():
            return True
    return False

# ===== БОТ =====
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

@dp.message(CommandStart())
async def start(message: types.Message):
    user_id = message.from_user.id
    user = get_user(user_id)
    if not user:
        user = create_user(user_id)
    
    access = has_access(user)
    premium = is_premium(user)
    status = "✅ Доступ активен" if access else "⏰ Пробный период закончился"
    premium_status = "💎 Премиум" if premium else "🆓 Базовый"
    
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📊 Открыть учёт", web_app=WebAppInfo(url=WEB_APP_URL))],
        [InlineKeyboardButton(text=f"💫 Оплатить ({PRICE_STARS} Stars)", callback_data="pay")]
    ])
    
    await message.answer(
        f"Ваш статус: {status}\nТариф: {premium_status}\n\nНажмите кнопку ниже, чтобы открыть приложение.",
        reply_markup=keyboard
    )

@dp.callback_query(F.data == "pay")
async def send_invoice(callback: types.CallbackQuery):
    await bot.send_invoice(
        chat_id=callback.from_user.id,
        title="Премиум-доступ к учёту",
        description=f"Подписка на 30 дней. Графики, анализ лидов, фильтры.",
        payload="sub_30",
        currency="XTR",
        prices=[LabeledPrice(label="Подписка", amount=PRICE_STARS)]
    )
    await callback.answer()

@dp.pre_checkout_query()
async def pre_checkout(query: PreCheckoutQuery):
    await query.answer(ok=True)

@dp.message(F.successful_payment)
async def payment_confirmed(message: types.Message):
    user_id = message.from_user.id
    user = get_user(user_id)
    if not user:
        user = create_user(user_id)
    
    now = datetime.now()
    if user["paid_until"]:
        start_date = max(now, datetime.fromisoformat(user["paid_until"]))
    else:
        start_date = now
    new_until = start_date + timedelta(days=30)
    
    cursor.execute("UPDATE users SET paid_until = ? WHERE user_id = ?", (new_until.isoformat(), user_id))
    conn.commit()
    
    await message.answer(f"✅ Оплата получена! Премиум-доступ продлён до {new_until.strftime('%d.%m.%Y')}.")

@dp.message(F.text.upper() == PROMO_CODE)
async def apply_promo(message: types.Message):
    user_id = message.from_user.id
    user = get_user(user_id)
    if not user:
        user = create_user(user_id)
    
    if user["promo"] == 1:
        await message.answer("Вы уже активировали этот промокод.")
        return
    
    cursor.execute("UPDATE users SET promo = 1 WHERE user_id = ?", (user_id,))
    conn.commit()
    await message.answer("✅ Промокод активирован! Премиум-доступ открыт навсегда.")

# ===== ОБРАБОТКА ДАННЫХ ИЗ MINI APP (если будете отправлять через sendData) =====
@dp.message(F.web_app_data)
async def handle_web_app_data(message: types.Message):
    # Здесь можно обрабатывать данные, отправленные из Mini App через tg.sendData()
    # Например, сохранять записи в базу
    await message.answer("Данные получены и сохранены.")

async def main():
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
