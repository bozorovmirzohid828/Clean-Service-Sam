import logging
import os
import psycopg2
from aiogram import Bot, F, Router, types
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
)

logger = logging.getLogger(__name__)
router = Router()

# Админ ёки диспетчер Telegram ID си
ADMIN_CHAT_ID = int(os.getenv("CLEANING_ADMIN_ID", os.getenv("ADMIN_ID", "2127846653")))

# 1. Клининг хизматлари (м² асосида)
CLEANING_SERVICES = {
    "basic": {"title": "Оддий уборка", "price": 12000, "unit": "м²"},
    "general": {"title": "Генеральный уборка", "price": 22000, "unit": "м²"},
    "after_repair": {"title": "После ремонта", "price": 28000, "unit": "м²"},
}

# 2. Қўшимча хизматлар
EXTRA_OPTIONS = {
    "windows": {"title": "Дераза ювиш", "price": 150000},
    "balcony": {"title": "Балкон тозалаш", "price": 100000},
    "express": {"title": "Шу кунлик тезкор чиқиш", "price": 80000},
}

# 3. Сотувдаги маҳсулотлар
SHOP_PRODUCTS = {
    "prod_1": {"title": "Универсал тозалаш гели (5 л)", "price": 95000},
    "prod_2": {"title": "Ойна ва кафель спрейи (1 л)", "price": 45000},
    "prod_3": {"title": "Микрофибра салфетка тўплами (5 дона)", "price": 60000},
}

STATUS_LABELS = {
    "new": "🆕 Янги",
    "accepted": "✅ Қабул қилинди",
    "on_way": "🚐 Бригада йўлда",
    "done": "🏁 Якунланди",
    "canceled": "❌ Бекор қилинган",
}


class OrderStates(StatesGroup):
    waiting_area = State()
    waiting_phone = State()
    waiting_address = State()
    waiting_date = State()


# --- POSTGRESQL БАЗА ФУНКЦИЯЛАРИ ---
def _get_database_url() -> str:
    return (os.getenv("DATABASE_URL") or "").strip()


def _get_pg_conn():
    db_url = _get_database_url()
    if not db_url:
        raise RuntimeError("DATABASE_URL муҳит ўзгарувчиси топилмади!")
    return psycopg2.connect(db_url)


def init_cleaning_db():
    conn = _get_pg_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS cleaning_orders (
                    id SERIAL PRIMARY KEY,
                    user_id BIGINT NOT NULL,
                    username TEXT,
                    full_name TEXT,
                    order_type TEXT NOT NULL,
                    phone TEXT NOT NULL,
                    address TEXT NOT NULL,
                    preferred_date TEXT NOT NULL,
                    items_text TEXT NOT NULL,
                    total_price BIGINT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'new',
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
        conn.commit()
    finally:
        conn.close()


def save_cleaning_order(record: dict) -> int:
    conn = _get_pg_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO cleaning_orders (
                    user_id, username, full_name, order_type,
                    phone, address, preferred_date, items_text,
                    total_price, status
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING id
                """,
                (
                    record["user_id"],
                    record["username"],
                    record["full_name"],
                    record["order_type"],
                    record["phone"],
                    record["address"],
                    record["preferred_date"],
                    record["items_text"],
                    record["total_price"],
                    record["status"],
                ),
            )
            order_id = cur.fetchone()[0]
        conn.commit()
        return int(order_id)
    finally:
        conn.close()


def update_cleaning_order_status(order_id: int, new_status: str) -> int | None:
    conn = _get_pg_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE cleaning_orders
                SET status = %s
                WHERE id = %s
                RETURNING user_id
                """,
                (new_status, order_id),
            )
            row = cur.fetchone()
        conn.commit()
        return int(row[0]) if row else None
    finally:
        conn.close()


def get_user_cleaning_orders(user_id: int, limit: int = 10) -> list[dict]:
    conn = _get_pg_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, total_price, status, preferred_date, address, items_text
                FROM cleaning_orders
                WHERE user_id = %s
                ORDER BY id DESC
                LIMIT %s
                """,
                (user_id, limit),
            )
            rows = cur.fetchall()
        return [
            {
                "id": r[0],
                "total_price": int(r[1] or 0),
                "status": r[2] or "new",
                "preferred_date": r[3] or "",
                "address": r[4] or "",
                "items_text": r[5] or "",
            }
            for r in rows
        ]
    finally:
        conn.close()


# Роутер уланганда жадвални тайёрлаш
@router.startup()
async def on_cleaning_startup():
    try:
        init_cleaning_db()
        logger.info("CLEANING DB initialized successfully.")
    except Exception as e:
        logger.error("CLEANING DB INIT ERROR: %s", e)


# --- КЛАВИАТУРАЛАР ВА ҲИСОБ-КИТОБ ---
def _main_cleaning_menu() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="🧹 Клининг буюртма"), KeyboardButton(text="🛍 Товар сотиб олиш")],
            [KeyboardButton(text="📋 Менинг буюртмаларим"), KeyboardButton(text="🔙 Асосий меню")],
        ],
        resize_keyboard=True,
    )


def _services_inline_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Оддий уборка — 12 000 сўм/м²", callback_data="srv:basic")],
            [InlineKeyboardButton(text="Генеральный уборка — 22 000 сўм/м²", callback_data="srv:general")],
            [InlineKeyboardButton(text="После ремонта — 28 000 сўм/м²", callback_data="srv:after_repair")],
            [InlineKeyboardButton(text="❌ Бекор қилиш", callback_data="cancel_order")],
        ]
    )


def _extras_inline_kb(selected_extras: list[str]) -> InlineKeyboardMarkup:
    rows = []
    for key, item in EXTRA_OPTIONS.items():
        mark = "✅ " if key in selected_extras else ""
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"{mark}{item['title']} (+{item['price']:,} сўм)",
                    callback_data=f"toggle_ext:{key}",
                )
            ]
        )
    rows.append([InlineKeyboardButton(text="➡️ Давом этиш", callback_data="extras_done")])
    rows.append([InlineKeyboardButton(text="❌ Бекор қилиш", callback_data="cancel_order")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _shop_inline_kb(cart: dict[str, int]) -> InlineKeyboardMarkup:
    rows = []
    for key, prod in SHOP_PRODUCTS.items():
        qty = cart.get(key, 0)
        qty_label = f" (саватда: {qty})" if qty > 0 else ""
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"➕ {prod['title']} — {prod['price']:,} сўм{qty_label}",
                    callback_data=f"add_prod:{key}",
                )
            ]
        )
    if cart:
        rows.append([InlineKeyboardButton(text="✅ Саватни расмийлаштириш", callback_data="checkout_cart")])
        rows.append([InlineKeyboardButton(text="🗑 Саватни тозалаш", callback_data="clear_cart")])
    rows.append([InlineKeyboardButton(text="❌ Бекор қилиш", callback_data="cancel_order")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _admin_order_kb(order_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ Қабул қилинди", callback_data=f"st:{order_id}:accepted"),
                InlineKeyboardButton(text="🚐 Бригада йўлда", callback_data=f"st:{order_id}:on_way"),
            ],
            [
                InlineKeyboardButton(text="🏁 Якунланди", callback_data=f"st:{order_id}:done"),
                InlineKeyboardButton(text="❌ Бекор", callback_data=f"st:{order_id}:canceled"),
            ],
        ]
    )


def _calc_order_total(data: dict) -> tuple[int, list[str]]:
    lines = []
    total = 0

    order_type = data.get("order_type")
    if order_type == "cleaning":
        srv = CLEANING_SERVICES.get(data.get("service_key", ""))
        if srv and data.get("area") is not None:
            area = float(data["area"])
            srv_sum = int(round(area * srv["price"]))
            total += srv_sum
            lines.append(f"• {srv['title']} ({area:g} {srv['unit']} × {srv['price']:,} сўм) = {srv_sum:,} сўм")

        for ext_key in data.get("extras", []):
            ext = EXTRA_OPTIONS.get(ext_key)
            if ext:
                total += ext["price"]
                lines.append(f"• Қўшимча: {ext['title']} = {ext['price']:,} сўм")

    elif order_type == "shop":
        for prod_key, qty in data.get("cart", {}).items():
            prod = SHOP_PRODUCTS.get(prod_key)
            if prod:
                item_sum = prod["price"] * qty
                total += item_sum
                lines.append(f"• {prod['title']} × {qty} = {item_sum:,} сўм")

    return total, lines


# --- МЕНЮ ВА БОШЛАШ ---
@router.message(CommandStart())
@router.message(F.text.in_(["🧹 Клининг ва сотув", "🔙 Асосий меню"]))
async def open_cleaning_menu(message: types.Message, state: FSMContext):
    await state.clear()
    await message.answer(
        "<b>Clean Service Sam — Клининг хизматлари ва сотув бўлими</b>\nКеракли бўлимни танланг:",
        parse_mode="HTML",
        reply_markup=_main_cleaning_menu(),
    )


@router.callback_query(F.data == "cancel_order")
async def cancel_order_cb(callback: types.CallbackQuery, state: FSMContext):
    await state.clear()
    try:
        await callback.message.edit_text("Буюртма бекор қилинди.")
    except Exception:
        pass
    await callback.message.answer("Бўлим менюси:", reply_markup=_main_cleaning_menu())
    await callback.answer()


# --- 1. КЛИНИНГ БУЮРТМА ОҚИМИ ---
@router.message(F.text == "🧹 Клининг буюртма")
async def start_cleaning_order(message: types.Message, state: FSMContext):
    await state.clear()
    await state.update_data(order_type="cleaning", extras=[])
    await message.answer("Тозалаш хизмати турини танланг:", reply_markup=_services_inline_kb())


@router.callback_query(F.data.startswith("srv:"))
async def select_cleaning_service(callback: types.CallbackQuery, state: FSMContext):
    srv_key = callback.data.split(":", 1)[1]
    srv = CLEANING_SERVICES.get(srv_key)
    if not srv:
        await callback.answer("Хизмат топилмади", show_alert=True)
        return

    await state.update_data(service_key=srv_key)
    await state.set_state(OrderStates.waiting_area)

    bonus_hint = ""
    if srv_key == "basic":
        bonus_hint = "\n🎁 <b>Бонус:</b> 50 м² ва ундан юқори майдонга қўшимча балкон/зона тозалаш совға"

    msg_text = (
        f"Танланди: <b>{srv['title']}</b> ({srv['price']:,} сўм/{srv['unit']})"
        f"{bonus_hint}\n\n"
        f"Майдонни ({srv['unit']}) рақамда киритинг (масалан: <code>75</code>):"
    )

    try:
        await callback.message.edit_text(msg_text, parse_mode="HTML")
    except Exception:
        await callback.message.answer(msg_text, parse_mode="HTML")
    await callback.answer()


@router.message(OrderStates.waiting_area)
async def receive_area(message: types.Message, state: FSMContext):
    raw = (message.text or "").replace(",", ".").strip()
    try:
        area = float(raw)
        if area <= 0 or area > 10000:
            raise ValueError
    except ValueError:
        await message.answer("⚠️ Майдонни мусбат рақамда киритинг (масалан: <code>65</code>):", parse_mode="HTML")
        return

    data = await state.get_data()
    extras = data.get("extras", [])
    service_key = data.get("service_key")
    await state.update_data(area=area)

    total, lines = _calc_order_total({**data, "area": area})
    details = "\n".join(lines)

    bonus_note = ""
    if service_key == "basic" and area >= 50:
        bonus_note = "\n🎁 Бонус (Оддий уборка): Биринчи буюртмага қўшимча балкон/зона тозалаш совға"

    await message.answer(
        f"Ҳозирги ҳисоб:\n{details}{bonus_note}\n\n"
        f"<b>Жами: {total:,} сўм</b>\n\n"
        f"Қўшимча хизматлар керак бўлса танланг ёки «Давом этиш» ни босинг:",
        parse_mode="HTML",
        reply_markup=_extras_inline_kb(extras),
    )

@router.callback_query(F.data.startswith("toggle_ext:"))
async def toggle_extra(callback: types.CallbackQuery, state: FSMContext):
    ext_key = callback.data.split(":", 1)[1]
    if ext_key not in EXTRA_OPTIONS:
        await callback.answer()
        return

    data = await state.get_data()
    extras = list(data.get("extras", []))
    if ext_key in extras:
        extras.remove(ext_key)
    else:
        extras.append(ext_key)

    await state.update_data(extras=extras)
    total, lines = _calc_order_total({**data, "extras": extras})
    details = "\n".join(lines)
    try:
        await callback.message.edit_text(
            f"Ҳозирги ҳисоб:\n{details}\n\n"
            f"<b>Жами: {total:,} сўм</b>\n\n"
            f"Қўшимча хизматларни белгиланг ёки «Давом этиш» ни босинг:",
            parse_mode="HTML",
            reply_markup=_extras_inline_kb(extras),
        )
    except Exception:
        pass
    await callback.answer()


@router.callback_query(F.data == "extras_done")
async def extras_done(callback: types.CallbackQuery, state: FSMContext):
    await state.set_state(OrderStates.waiting_phone)
    phone_kb = ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text="📱 Рақамни юбориш", request_contact=True)]],
        resize_keyboard=True,
        one_time_keyboard=True,
    )
    try:
        await callback.message.delete()
    except Exception:
        pass
    await callback.message.answer(
        "Боғланиш учун телефон рақамингизни юборинг ёки ёзиб қолдиринг:",
        reply_markup=phone_kb,
    )
    await callback.answer()


# --- 2. ТОВАР СОТУВИ (САВАТ) ОҚИМИ ---
@router.message(F.text == "🛍 Товар сотиб олиш")
async def open_shop(message: types.Message, state: FSMContext):
    await state.clear()
    await state.update_data(order_type="shop", cart={})
    await message.answer(
        "Тозалаш воситалари ва анжомлар каталоги:\nКеракли товарни босиб саватга қўшинг:",
        reply_markup=_shop_inline_kb({}),
    )


@router.callback_query(F.data.startswith("add_prod:"))
async def add_to_cart(callback: types.CallbackQuery, state: FSMContext):
    prod_key = callback.data.split(":", 1)[1]
    if prod_key not in SHOP_PRODUCTS:
        await callback.answer()
        return

    data = await state.get_data()
    cart = dict(data.get("cart", {}))
    cart[prod_key] = cart.get(prod_key, 0) + 1
    await state.update_data(order_type="shop", cart=cart)

    total, lines = _calc_order_total({"order_type": "shop", "cart": cart})
    cart_summary = "\n".join(lines)
    try:
        await callback.message.edit_text(
            f"🛒 <b>Сават:</b>\n{cart_summary}\n\n<b>Жами: {total:,} сўм</b>",
            parse_mode="HTML",
            reply_markup=_shop_inline_kb(cart),
        )
    except Exception:
        pass
    await callback.answer("Саватга қўшилди")


@router.callback_query(F.data == "clear_cart")
async def clear_cart_cb(callback: types.CallbackQuery, state: FSMContext):
    await state.update_data(cart={})
    try:
        await callback.message.edit_text(
            "Сават тозаланди. Товар танланг:",
            reply_markup=_shop_inline_kb({}),
        )
    except Exception:
        pass
    await callback.answer()


@router.callback_query(F.data == "checkout_cart")
async def checkout_cart_cb(callback: types.CallbackQuery, state: FSMContext):
    data = await state.get_data()
    if not data.get("cart"):
        await callback.answer("Сават бўш!", show_alert=True)
        return

    await state.set_state(OrderStates.waiting_phone)
    phone_kb = ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text="📱 Рақамни юбориш", request_contact=True)]],
        resize_keyboard=True,
        one_time_keyboard=True,
    )
    try:
        await callback.message.delete()
    except Exception:
        pass
    await callback.message.answer(
        "Етказиб бериш учун телефон рақамингизни юборинг ёки ёзинг:",
        reply_markup=phone_kb,
    )
    await callback.answer()


# --- 3. КОНТАКТ, МАНЗИЛ ВА САНА ---
@router.message(OrderStates.waiting_phone)
async def receive_phone(message: types.Message, state: FSMContext):
    phone = message.contact.phone_number if message.contact else (message.text or "").strip()
    if len(phone) < 7:
        await message.answer("⚠️ Тўғри телефон рақам киритинг ёки тугма орқали юборинг.")
        return

    await state.update_data(phone=phone)
    await state.set_state(OrderStates.waiting_address)
    await message.answer(
        "Манзил ёки мўлжални ёзиб қолдиринг (масалан: <i>Самарқанд ш., Рудакий к., 45-уй</i>):",
        parse_mode="HTML",
        reply_markup=ReplyKeyboardRemove(),
    )


@router.message(OrderStates.waiting_address)
async def receive_address(message: types.Message, state: FSMContext):
    address = (message.text or "").strip()
    if len(address) < 4:
        await message.answer("⚠️ Манзилни аниқроқ ёзинг.")
        return

    await state.update_data(address=address)
    await state.set_state(OrderStates.waiting_date)
    await message.answer(
        "Қулай сана ва вақтни ёзинг (масалан: <code>2026-11-30 10:00</code>):",
        parse_mode="HTML",
    )


BONUS_MIN_AREA = 50
BONUS_TEXT = "🎁 Бонус (Оддий уборка): Биринчи буюртмага қўшимча балкон/зона тозалаш совға"


def _get_basic_bonus_text(service_key: str | None, area: float | int | None = None) -> str:
    if service_key != "basic":
        return ""
    if area is None:
        return f"\n🎁 <b>Бонус:</b> {BONUS_MIN_AREA} м² ва ундан юқори майдонга қўшимча балкон/зона тозалаш совға"
    if float(area) >= BONUS_MIN_AREA:
        return BONUS_TEXT
    return ""


@router.message(OrderStates.waiting_date)
async def finalize_order(message: types.Message, state: FSMContext, bot: Bot):
    preferred_date = (message.text or "").strip()
    if not preferred_date:
        await message.answer("⚠️ Сана ва вақтни киритинг.")
        return

    data = await state.get_data()
    total, lines = _calc_order_total(data)

    order_type = data.get("order_type", "cleaning")
    service_key = data.get("service_key")
    area = float(data.get("area") or 0)

    if order_type == "cleaning":
        bonus_line = _get_basic_bonus_text(service_key, area)
        if bonus_line:
            lines.append(bonus_line)

    items_text = "\n".join(lines)
    user = message.from_user

    record = {
        "user_id": user.id,
        "username": user.username or "",
        "full_name": user.full_name or "Мижоз",
        "order_type": order_type,
        "phone": data["phone"],
        "address": data["address"],
        "preferred_date": preferred_date,
        "items_text": items_text,
        "total_price": total,
        "status": "new",
    }

    try:
        order_id = save_cleaning_order(record)
    except Exception as e:
        logger.error("SAVE CLEANING ORDER ERROR: %s", e)
        await message.answer(f"❌ Буюртмани базага сақлашда хатолик: <code>{e}</code>", parse_mode="HTML")
        return

    await state.clear()

    client_msg = (
        f"✅ <b>Буюртма №{order_id} қабул қилинди!</b>\n\n"
        f"{items_text}\n"
        f"💰 <b>Жами сумма: {total:,} сўм</b>\n"
        f"📍 Манзил: {record['address']}\n"
        f"📅 Вақт: {record['preferred_date']}\n"
        f"📞 Телефон: <code>{record['phone']}</code>\n\n"
        f"Оператор тез орада сиз билан боғланади."
    )
    await message.answer(client_msg, parse_mode="HTML", reply_markup=_main_cleaning_menu())

    if ADMIN_CHAT_ID:
        user_link = f"@{user.username}" if user.username else f"ID: <code>{user.id}</code>"
        admin_msg = (
            f"🆕 <b>Янги буюртма №{order_id}</b>\n"
            f"👤 Мижоз: {record['full_name']} ({user_link})\n"
            f"📞 Тел: <code>{record['phone']}</code>\n"
            f"📍 Манзил: {record['address']}\n"
            f"📅 Вақт: {record['preferred_date']}\n\n"
            f"<b>Таркиби:</b>\n{items_text}\n"
            f"💰 <b>Сумма: {total:,} сўм</b>"
        )
        try:
            await bot.send_message(
                chat_id=ADMIN_CHAT_ID,
                text=admin_msg,
                parse_mode="HTML",
                reply_markup=_admin_order_kb(order_id),
            )
        except Exception as e:
            logger.error("SEND ADMIN ORDER ERROR: %s", e)
            

# --- 4. АДМИН СТАТУС БОШҚАРУВИ ВА МИЖОЗ БУЮРТМАЛАРИ ---
@router.callback_query(F.data.startswith("st:"))
async def change_order_status(callback: types.CallbackQuery, bot: Bot):
    _, raw_id, new_status = callback.data.split(":", 2)
    order_id = int(raw_id)

    try:
        target_user_id = update_cleaning_order_status(order_id, new_status)
    except Exception as e:
        await callback.answer(f"База хатоси: {e}", show_alert=True)
        return

    if not target_user_id:
        await callback.answer("Буюртма топилмади", show_alert=True)
        return

    label = STATUS_LABELS.get(new_status, new_status)
    updated_text = (callback.message.text or "") + f"\n\n📌 <b>Ҳолат:</b> {label}"
    try:
        await callback.message.edit_text(updated_text, parse_mode="HTML")
    except Exception:
        pass

    try:
        await bot.send_message(
            chat_id=target_user_id,
            text=f"🔔 <b>Буюртма №{order_id} ҳолати янгиланди:</b> {label}",
            parse_mode="HTML",
        )
    except Exception:
        pass
    await callback.answer(f"Ҳолат: {label}")


@router.message(F.text == "📋 Менинг буюртмаларим")
async def my_orders(message: types.Message):
    try:
        user_orders = get_user_cleaning_orders(message.from_user.id, limit=10)
    except Exception as e:
        await message.answer(f"❌ Буюртмаларни ўқишда хатолик: <code>{e}</code>", parse_mode="HTML")
        return

    if not user_orders:
        await message.answer("Сизда ҳали буюртмалар мавжуд эмас.")
        return

    text_parts = ["📋 <b>Сизнинг буюртмаларингиз:</b>\n"]
    for o in user_orders:
        st = STATUS_LABELS.get(o["status"], o["status"])
        text_parts.append(
            f"• <b>№{o['id']}</b> — {o['total_price']:,} сўм | {st}\n"
            f"  📅 {o['preferred_date']} | 📍 {o['address']}"
        )
    await message.answer("\n".join(text_parts), parse_mode="HTML")
