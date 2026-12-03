import asyncio
import sqlite3
import json
import os
from datetime import datetime, timedelta
from aiogram import Bot, Dispatcher, types, F
from aiogram.types import WebAppInfo, InlineKeyboardMarkup, InlineKeyboardButton, LabeledPrice, PreCheckoutQuery, ReplyKeyboardMarkup, KeyboardButton
from aiogram.filters import CommandStart
from aiohttp import web

# ===== НАСТРОЙКИ =====
BOT_TOKEN = os.environ.get("BOT_TOKEN", "9140839593:AAGKE-NiRaC31yC5jKGoWsQP5zC4pyY1qnA")
WEB_APP_URL = "https://ea6572ba.chervonets.pages.dev"
API_PORT = int(os.environ.get("PORT", 8080))
TRIAL_DAYS = 10
PRICE_STARS = 100
PROMO_CODES = ["HALYAVA", "RAZRAB"]
TEMP_PROMO = "POTESTIM"
TEMP_PROMO_DAYS = 3

# ===== БАЗА ДАННЫХ =====
DB_PATH = "/data/users.db"
conn = sqlite3.connect(DB_PATH, check_same_thread=False)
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
    product TEXT DEFAULT '',
    date TEXT,
    created_at TEXT
)''')

cursor.execute('''CREATE TABLE IF NOT EXISTS categories (
    user_id INTEGER,
    type TEXT,
    name TEXT,
    PRIMARY KEY (user_id, type, name)
)''')

cursor.execute('''CREATE TABLE IF NOT EXISTS planner (
    id INTEGER PRIMARY KEY,
    user_id INTEGER,
    title TEXT,
    amount REAL,
    date TEXT,
    time TEXT DEFAULT '',
    subtasks TEXT DEFAULT '[]',
    done INTEGER DEFAULT 0,
    created_at TEXT
)''')

conn.commit()

def migrate_db():
    cursor.execute("PRAGMA table_info(records)")
    records_cols = [row[1] for row in cursor.fetchall()]
    if 'product' not in records_cols:
        cursor.execute("ALTER TABLE records ADD COLUMN product TEXT DEFAULT ''")
    if 'comment' in records_cols:
        pass
    
    cursor.execute("PRAGMA table_info(planner)")
    planner_cols = [row[1] for row in cursor.fetchall()]
    if 'time' not in planner_cols:
        cursor.execute("ALTER TABLE planner ADD COLUMN time TEXT DEFAULT ''")
    if 'subtasks' not in planner_cols:
        cursor.execute("ALTER TABLE planner ADD COLUMN subtasks TEXT DEFAULT '[]'")
    
    conn.commit()
    print("Миграция завершена")

migrate_db()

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

def get_user_data(user_id):
    cursor.execute("SELECT id, type, amount, category, lead, product, date FROM records WHERE user_id = ? ORDER BY date DESC", (user_id,))
    records = [{"id": r[0], "type": r[1], "amount": r[2], "category": r[3], "lead": r[4], "product": r[5] or "", "date": r[6]} for r in cursor.fetchall()]
    
    cursor.execute("SELECT type, name FROM categories WHERE user_id = ?", (user_id,))
    categories = {"expense": [], "income": []}
    for r in cursor.fetchall():
        if r[0] in categories:
            categories[r[0]].append(r[1])
    if not categories["expense"]:
        categories["expense"] = ['Материалы', 'Инструмент', 'Аренда', 'Транспорт', 'Реклама', 'Прочее']
    if not categories["income"]:
        categories["income"] = ['Заказ', 'Аванс', 'Продажа изделия', 'Прочее']
    
    cursor.execute("SELECT id, title, amount, date, time, subtasks, done FROM planner WHERE user_id = ? ORDER BY created_at DESC", (user_id,))
    planner = []
    for r in cursor.fetchall():
        try:
            subtasks = json.loads(r[5]) if r[5] else []
        except:
            subtasks = []
        planner.append({"id": r[0], "title": r[1], "amount": r[2], "date": r[3], "time": r[4] or "", "subtasks": subtasks, "done": bool(r[6])})
    
    return {"records": records, "categories": categories, "planner": planner}

# ===== HTTP-СЕРВЕР =====
@web.middleware
async def cors_middleware(request, handler):
    if request.method == "OPTIONS":
        response = web.Response()
    else:
        response = await handler(request)
    response.headers["Access-Control-Allow-Origin"] = "*"
    response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    response.headers["Access-Control-Allow-Headers"] = "Content-Type"
    return response

async def handle_sync(request):
    user_id = request.query.get('user_id')
    if not user_id:
        return web.json_response({"error": "user_id required"}, status=400)
    try:
        user_id = int(user_id)
    except:
        return web.json_response({"error": "invalid user_id"}, status=400)
    
    user = get_user(user_id)
    if not user:
        user = create_user(user_id)
    
    data = get_user_data(user_id)
    data["isPremium"] = is_premium(user)
    data["hasAccess"] = has_access(user)
    return web.json_response(data)

async def handle_add_record(request):
    try:
        payload = await request.json()
        user_id = payload.get("user_id")
        record = payload.get("record")
        if not user_id or not record:
            return web.json_response({"error": "user_id and record required"}, status=400)
        cursor.execute(
            "INSERT OR REPLACE INTO records (id, user_id, type, amount, category, lead, product, date, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (record["id"], user_id, record["type"], record["amount"], record["category"], record.get("lead", ""), record.get("product", ""), record["date"], datetime.now().isoformat())
        )
        conn.commit()
        return web.json_response({"ok": True})
    except Exception as e:
        return web.json_response({"error": str(e)}, status=500)

async def handle_edit_record(request):
    try:
        payload = await request.json()
        user_id = payload.get("user_id")
        record = payload.get("record")
        if not user_id or not record:
            return web.json_response({"error": "user_id and record required"}, status=400)
        cursor.execute(
            "UPDATE records SET type=?, amount=?, category=?, lead=?, product=?, date=? WHERE id=? AND user_id=?",
            (record["type"], record["amount"], record["category"], record.get("lead", ""), record.get("product", ""), record["date"], record["id"], user_id)
        )
        conn.commit()
        return web.json_response({"ok": True})
    except Exception as e:
        return web.json_response({"error": str(e)}, status=500)

async def handle_delete_record(request):
    try:
        payload = await request.json()
        user_id = payload.get("user_id")
        record_id = payload.get("recordId")
        if not user_id or not record_id:
            return web.json_response({"error": "user_id and recordId required"}, status=400)
        cursor.execute("DELETE FROM records WHERE id = ? AND user_id = ?", (record_id, user_id))
        conn.commit()
        return web.json_response({"ok": True})
    except Exception as e:
        return web.json_response({"error": str(e)}, status=500)

async def handle_save_categories(request):
    try:
        payload = await request.json()
        user_id = payload.get("user_id")
        categories = payload.get("categories")
        if not user_id or not categories:
            return web.json_response({"error": "user_id and categories required"}, status=400)
        cursor.execute("DELETE FROM categories WHERE user_id = ?", (user_id,))
        for type_, names in categories.items():
            for name in names:
                cursor.execute("INSERT OR IGNORE INTO categories (user_id, type, name) VALUES (?, ?, ?)", (user_id, type_, name))
        conn.commit()
        return web.json_response({"ok": True})
    except Exception as e:
        return web.json_response({"error": str(e)}, status=500)

async def handle_add_planner(request):
    try:
        payload = await request.json()
        user_id = payload.get("user_id")
        task = payload.get("task")
        if not user_id or not task:
            return web.json_response({"error": "user_id and task required"}, status=400)
        subtasks_json = json.dumps(task.get("subtasks", []), ensure_ascii=False)
        cursor.execute(
            "INSERT OR REPLACE INTO planner (id, user_id, title, amount, date, time, subtasks, done, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (task["id"], user_id, task["title"], task["amount"], task.get("date"), task.get("time", ""), subtasks_json, 0, datetime.now().isoformat())
        )
        conn.commit()
        return web.json_response({"ok": True})
    except Exception as e:
        return web.json_response({"error": str(e)}, status=500)

async def handle_update_planner(request):
    try:
        payload = await request.json()
        user_id = payload.get("user_id")
        task = payload.get("task")
        if not user_id or not task:
            return web.json_response({"error": "user_id and task required"}, status=400)
        subtasks_json = json.dumps(task.get("subtasks", []), ensure_ascii=False)
        cursor.execute(
            "UPDATE planner SET title=?, amount=?, date=?, time=?, subtasks=? WHERE id=? AND user_id=?",
            (task["title"], task["amount"], task.get("date"), task.get("time", ""), subtasks_json, task["id"], user_id)
        )
        conn.commit()
        return web.json_response({"ok": True})
    except Exception as e:
        return web.json_response({"error": str(e)}, status=500)

async def handle_complete_planner(request):
    try:
        payload = await request.json()
        user_id = payload.get("user_id")
        task_id = payload.get("taskId")
        record = payload.get("record")
        if not user_id or not task_id:
            return web.json_response({"error": "user_id and taskId required"}, status=400)
        cursor.execute("UPDATE planner SET done = 1 WHERE id = ? AND user_id = ?", (task_id, user_id))
        if record:
            cursor.execute(
                "INSERT OR REPLACE INTO records (id, user_id, type, amount, category, lead, product, date, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (record["id"], user_id, record["type"], record["amount"], record["category"], record.get("lead", ""), record.get("product", ""), record["date"], datetime.now().isoformat())
            )
        conn.commit()
        return web.json_response({"ok": True})
    except Exception as e:
        return web.json_response({"error": str(e)}, status=500)

async def handle_uncomplete_planner(request):
    try:
        payload = await request.json()
        user_id = payload.get("user_id")
        task_id = payload.get("taskId")
        if not user_id or not task_id:
            return web.json_response({"error": "user_id and taskId required"}, status=400)
        cursor.execute("UPDATE planner SET done = 0 WHERE id = ? AND user_id = ?", (task_id, user_id))
        conn.commit()
        return web.json_response({"ok": True})
    except Exception as e:
        return web.json_response({"error": str(e)}, status=500)

async def handle_delete_planner(request):
    try:
        payload = await request.json()
        user_id = payload.get("user_id")
        task_id = payload.get("taskId")
        if not user_id or not task_id:
            return web.json_response({"error": "user_id and taskId required"}, status=400)
        cursor.execute("DELETE FROM planner WHERE id = ? AND user_id = ?", (task_id, user_id))
        conn.commit()
        return web.json_response({"ok": True})
    except Exception as e:
        return web.json_response({"error": str(e)}, status=500)

async def handle_activate_promo(request):
    try:
        payload = await request.json()
        user_id = payload.get("user_id")
        code = payload.get("code", "").upper()
        if not user_id:
            return web.json_response({"error": "user_id required"}, status=400)
        
        if code in PROMO_CODES:
            cursor.execute("UPDATE users SET promo_activated = 1 WHERE user_id = ?", (user_id,))
            conn.commit()
            return web.json_response({"ok": True, "type": "permanent"})
        
        if code == TEMP_PROMO:
            user = get_user(user_id)
            if not user:
                user = create_user(user_id)
            now = datetime.now()
            if user["paid_until"]:
                start_date = max(now, datetime.fromisoformat(user["paid_until"]))
            else:
                start_date = now
            new_until = start_date + timedelta(days=TEMP_PROMO_DAYS)
            cursor.execute("UPDATE users SET paid_until = ? WHERE user_id = ?", (new_until.isoformat(), user_id))
            conn.commit()
            return web.json_response({"ok": True, "type": "temporary", "until": new_until.isoformat()})
        
        return web.json_response({"error": "invalid promo code"}, status=400)
    except Exception as e:
        return web.json_response({"error": str(e)}, status=500)

# ===== БОТ =====
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

def get_main_keyboard():
    keyboard = ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="📊 Открыть учёт", web_app=WebAppInfo(url=WEB_APP_URL))],
            [KeyboardButton(text="💫 Оформить премиум")]
        ],
        resize_keyboard=True
    )
    return keyboard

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
    
    await message.answer(
        f"Ваш статус: {status}\nТариф: {premium_status}\n\nНажмите кнопку ниже, чтобы открыть приложение.",
        reply_markup=get_main_keyboard()
    )

@dp.message(F.text == "💫 Оформить премиум")
async def premium_button(message: types.Message):
    user_id = message.from_user.id
    user = get_user(user_id)
    if not user:
        user = create_user(user_id)
    
    if is_premium(user):
        await message.answer("✅ У вас уже активен премиум-доступ!")
        return
    
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"💫 Оплатить ({PRICE_STARS} Stars)", callback_data="pay")]
    ])
    await message.answer(
        f"💎 Премиум-доступ открывает:\n"
        f"• 📊 Графики и анализ лидов\n"
        f"• 📋 Планировщик заказов с подзадачами\n"
        f"• 🏆 Топ товаров по продажам\n"
        f"• 🚀 Приоритетную поддержку\n\n"
        f"Стоимость: {PRICE_STARS} Stars (~150 ₽) в месяц.",
        reply_markup=keyboard
    )

@dp.callback_query(F.data == "pay")
async def send_invoice(callback: types.CallbackQuery):
    await bot.send_invoice(
        chat_id=callback.from_user.id,
        title="Премиум-доступ к учёту",
        description="Подписка на 30 дней. Графики, анализ лидов, топ товаров, планировщик с подзадачами.",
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

@dp.message(F.text.upper().in_(PROMO_CODES + [TEMP_PROMO]))
async def apply_promo(message: types.Message):
    user_id = message.from_user.id
    user = get_user(user_id)
    if not user:
        user = create_user(user_id)
    
    code = message.text.upper()
    
    if code in PROMO_CODES:
        if user["promo"] == 1:
            await message.answer("Вы уже активировали бессрочный промокод.")
            return
        cursor.execute("UPDATE users SET promo_activated = 1 WHERE user_id = ?", (user_id,))
        conn.commit()
        await message.answer("✅ Промокод активирован! Премиум-доступ открыт навсегда.")
        return
    
    if code == TEMP_PROMO:
        now = datetime.now()
        if user["paid_until"]:
            start_date = max(now, datetime.fromisoformat(user["paid_until"]))
        else:
            start_date = now
        new_until = start_date + timedelta(days=TEMP_PROMO_DAYS)
        cursor.execute("UPDATE users SET paid_until = ? WHERE user_id = ?", (new_until.isoformat(), user_id))
        conn.commit()
        await message.answer(f"✅ Промокод активирован! Премиум-доступ открыт на {TEMP_PROMO_DAYS} дня (до {new_until.strftime('%d.%m.%Y %H:%M')}).")
        return

# ===== ЗАПУСК =====
async def start_http_server():
    app = web.Application(middlewares=[cors_middleware])
    app.router.add_get('/sync', handle_sync)
    app.router.add_post('/add_record', handle_add_record)
    app.router.add_post('/edit_record', handle_edit_record)
    app.router.add_post('/delete_record', handle_delete_record)
    app.router.add_post('/save_categories', handle_save_categories)
    app.router.add_post('/add_planner', handle_add_planner)
    app.router.add_post('/update_planner', handle_update_planner)
    app.router.add_post('/complete_planner', handle_complete_planner)
    app.router.add_post('/uncomplete_planner', handle_uncomplete_planner)
    app.router.add_post('/delete_planner', handle_delete_planner)
    app.router.add_post('/activate_promo', handle_activate_promo)
    
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, '0.0.0.0', API_PORT)
    await site.start()
    print(f"HTTP server started on port {API_PORT}")

async def main():
    http_task = asyncio.create_task(start_http_server())
    polling_task = asyncio.create_task(dp.start_polling(bot))
    await asyncio.gather(http_task, polling_task)

if __name__ == "__main__":
    asyncio.run(main())
