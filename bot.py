import asyncio
import sqlite3
import json
from datetime import datetime, timedelta
from aiogram import Bot, Dispatcher, types, F
from aiogram.types import WebAppInfo, InlineKeyboardMarkup, InlineKeyboardButton, LabeledPrice, PreCheckoutQuery
from aiogram.filters import CommandStart

# ===== НАСТРОЙКИ =====
BOT_TOKEN = "ВАШ_ТОКЕН"
WEB_APP_URL = "https://karjalanpartisaanit.github.io/chervonets/"
TRIAL_DAYS = 10
PRICE_STARS = 100
PROMO_CODE = "HALYAVA"

# ===== БАЗА ДАННЫХ =====
conn = sqlite3.connect('users.db', check_same_thread=False)
cursor = conn.cursor()

cursor.execute('''CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY,
    registered_at TEXT,
    paid_until TEXT,
    promo_activated INTEGER DEFAULT 0
)''')

cursor.execute('''CREATE TABLE IF NOT EXISTS records (
    id INTEGER PRIMARY KEY,
    user_id INTEGER,
    type TEXT,
    amount REAL,
    category TEXT,
    lead TEXT,
    date TEXT,
    created_at TEXT
)''')

cursor.execute('''CREATE TABLE IF NOT EXISTS categories (
    user_id INTEGER,
    type TEXT,
    name TEXT,
    PRIMARY KEY (user_id, type, name)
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
    if user["promo"] == 1:
        return True
    if user["paid_until"]:
        paid_until = datetime.fromisoformat(user["paid_until"])
        if paid_until > datetime.now():
            return True
    return False

def get_user_records(user_id):
    cursor.execute("SELECT id, type, amount, category, lead, date FROM records WHERE user_id = ? ORDER BY date DESC", (user_id,))
    rows = cursor.fetchall()
    return [{"id": r[0], "type": r[1], "amount": r[2], "category": r[3], "lead": r[4], "date": r[5]} for r in rows]

def get_user_categories(user_id):
    cursor.execute("SELECT type, name FROM categories WHERE user_id = ?", (user_id,))
    rows = cursor.fetchall()
    result = {"expense": [], "income": []}
    for r in rows:
        if r[0] in result:
            result[r[0]].append(r[1])
    # Если категорий нет — вернём дефолтные
    if not result["expense"]:
        result["expense"] = ['Материалы', 'Инструмент', 'Аренда', 'Транспорт', 'Реклама', 'Прочее']
    if not result["income"]:
        result["income"] = ['Заказ', 'Аванс', 'Продажа изделия', 'Прочее']
    return result

def save_user_categories(user_id, categories):
    cursor.execute("DELETE FROM categories WHERE user_id = ?", (user_id,))
    for type_, names in categories.items():
        for name in names:
            cursor.execute("INSERT OR IGNORE INTO categories (user_id, type, name) VALUES (?, ?, ?)", (user_id, type_, name))
    conn.commit()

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
        description="Подписка на 30 дней. Графики, анализ лидов, фильтры.",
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

# ===== ОБРАБОТКА ДАННЫХ ИЗ MINI APP =====
@dp.message(F.web_app_data)
async def handle_web_app_data(message: types.Message):
    user_id = message.from_user.id
    user = get_user(user_id)
    if not user:
        user = create_user(user_id)
    
    try:
        payload = json.loads(message.web_app_data.data)
        action = payload.get("action")
        
        if action == "add_record":
            record = payload.get("record")
            if record:
                cursor.execute(
                    "INSERT OR REPLACE INTO records (id, user_id, type, amount, category, lead, date, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (record["id"], user_id, record["type"], record["amount"], record["category"], record.get("lead", ""), record["date"], datetime.now().isoformat())
                )
                conn.commit()
                await message.answer("✅ Запись сохранена на сервере.")
        
        elif action == "delete_record":
            record_id = payload.get("recordId")
            if record_id:
                cursor.execute("DELETE FROM records WHERE id = ? AND user_id = ?", (record_id, user_id))
                conn.commit()
                await message.answer("🗑 Запись удалена с сервера.")
        
        elif action == "categories_updated":
            categories = payload.get("data", {}).get("categories")
            if categories:
                save_user_categories(user_id, categories)
                await message.answer("✅ Категории сохранены.")
        
        elif action == "promo_activated":
            cursor.execute("UPDATE users SET promo_activated = 1 WHERE user_id = ?", (user_id,))
            conn.commit()
            await message.answer("✅ Промокод активирован на сервере.")
        
        elif action == "sync_request":
            # Отправляем данные обратно пользователю (можно через отдельное сообщение или сохранить для загрузки)
            records = get_user_records(user_id)
            categories = get_user_categories(user_id)
            await message.answer(f"📊 Синхронизация: {len(records)} записей, {len(categories['expense'])} категорий расходов.")
    
    except Exception as e:
        await message.answer(f"⚠️ Ошибка обработки данных: {str(e)}")

async def main():
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
