import asyncio
import os
import random
import sqlite3
import time

from aiogram import Bot, Dispatcher, F, Router
from aiogram.filters import Command, CommandObject
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

TOKEN = os.getenv("BOT_TOKEN", "9068130514:AAE7Z8cXc3WPsLZ4344MQbnDwiVbMZWYZ-E")

START_COINS = 500
DAY = 24 * 60 * 60

WHEEL_SECTORS = [
    (50, 30),
    (100, 25),
    (150, 18),
    (250, 12),
    (400, 7),
    (600, 4),
    (1000, 1),
    ("luck", 3),
]

SLOT_SYMBOLS = ["🍒", "🍋", "🔔", "⭐", "7️⃣"]

RED_NUMBERS = {1, 3, 5, 7, 9, 12, 14, 16, 18, 19, 21, 23, 25, 27, 30, 32, 34, 36}

db = sqlite3.connect("casino.db")
db.execute(
    """CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY,
        name TEXT,
        coins INTEGER
    )"""
)
existing = {row[1] for row in db.execute("PRAGMA table_info(users)")}
if "last_spin" not in existing:
    db.execute("ALTER TABLE users ADD COLUMN last_spin INTEGER DEFAULT 0")
if "luck_until" not in existing:
    db.execute("ALTER TABLE users ADD COLUMN luck_until INTEGER DEFAULT 0")
db.commit()


def get_coins(msg: Message) -> int:
    user = msg.from_user
    row = db.execute("SELECT coins FROM users WHERE id = ?", (user.id,)).fetchone()
    if row is None:
        db.execute(
            "INSERT INTO users (id, name, coins) VALUES (?, ?, ?)",
            (user.id, user.full_name, START_COINS),
        )
        db.commit()
        return START_COINS
    db.execute("UPDATE users SET name = ? WHERE id = ?", (user.full_name, user.id))
    db.commit()
    return row[0]


def coins_of(user_id: int) -> int:
    row = db.execute("SELECT coins FROM users WHERE id = ?", (user_id,)).fetchone()
    return row[0] if row else 0


def add_coins(user_id: int, delta: int):
    db.execute("UPDATE users SET coins = coins + ? WHERE id = ?", (delta, user_id))
    db.commit()


def luck_left(user_id: int) -> int:
    row = db.execute("SELECT luck_until FROM users WHERE id = ?", (user_id,)).fetchone()
    return max(0, row[0] - int(time.time())) if row else 0


def with_luck(user_id: int, profit: int):
    if profit > 0 and luck_left(user_id) > 0:
        return profit * 2, "\n✨ Удача х2: виграш подвоєно!"
    return profit, ""


def parse_bet(arg, coins: int):
    if not arg or not arg.isdigit():
        return None, "Напиши ставку числом, наприклад: /slots 50"
    bet = int(arg)
    if bet <= 0:
        return None, "Ставка має бути більшою за 0."
    if bet > coins:
        return None, f"Не вистачає монет. Твій баланс: {coins} 🪙"
    return bet, None


def fmt_time(seconds: int) -> str:
    return f"{seconds // 3600} г {seconds % 3600 // 60} хв"


router = Router()


@router.message(Command("start"))
async def cmd_start(msg: Message):
    coins = get_coins(msg)
    await msg.answer(
        f"Привіт, {msg.from_user.first_name}! 🎰\n"
        f"Це міні-казино на віртуальних монетах. Твій баланс: {coins} 🪙\n\n"
        "/wheel - колесо фортуни (раз на 24 год)\n"
        "/blackjack <ставка> - блекджек\n"
        "/roulette <ставка> <червоне|чорне|парне|непарне|число> - рулетка\n"
        "/slots <ставка> - слоти\n"
        "/coinflip <ставка> <орел|решка> - орел чи решка\n"
        "/balance - баланс\n"
        "/top - найбагатші гравці"
    )


@router.message(Command("balance"))
async def cmd_balance(msg: Message):
    coins = get_coins(msg)
    text = f"💰 Баланс: {coins} 🪙"
    left = luck_left(msg.from_user.id)
    if left:
        text += f"\n✨ Удача х2 діє ще {fmt_time(left)}"
    await msg.answer(text)


@router.message(Command("top"))
async def cmd_top(msg: Message):
    rows = db.execute(
        "SELECT name, coins FROM users ORDER BY coins DESC LIMIT 10"
    ).fetchall()
    if not rows:
        await msg.answer("Поки що немає гравців.")
        return
    lines = [f"{i}. {name} - {coins} 🪙" for i, (name, coins) in enumerate(rows, 1)]
    await msg.answer("🏆 Найбагатші гравці:\n" + "\n".join(lines))


@router.message(Command("wheel", "daily"))
async def cmd_wheel(msg: Message):
    get_coins(msg)
    uid = msg.from_user.id
    now = int(time.time())
    last = db.execute("SELECT last_spin FROM users WHERE id = ?", (uid,)).fetchone()[0]

    if now - last < DAY:
        await msg.answer(f"⏳ Ти вже крутив колесо. Наступна спроба через {fmt_time(DAY - (now - last))}.")
        return

    prizes = [s[0] for s in WHEEL_SECTORS]
    weights = [s[1] for s in WHEEL_SECTORS]
    prize = random.choices(prizes, weights=weights, k=1)[0]

    db.execute("UPDATE users SET last_spin = ? WHERE id = ?", (now, uid))
    db.commit()

    spinning = await msg.answer("🎡 Колесо фортуни крутиться...")
    await asyncio.sleep(2)

    if prize == "luck":
        db.execute("UPDATE users SET luck_until = ? WHERE id = ?", (now + DAY, uid))
        db.commit()
        await spinning.edit_text(
            "🌟🌟🌟 НАЙРІДКІСНІШИЙ СЕКТОР! 🌟🌟🌟\n"
            "✨ Удача х2 на 24 години!\n"
            "Усі твої виграші в іграх будуть подвоєні."
        )
    else:
        add_coins(uid, prize)
        await spinning.edit_text(
            f"🎡 Випало: {prize} 🪙\nБаланс: {coins_of(uid)} 🪙"
        )


@router.message(Command("coinflip"))
async def cmd_coinflip(msg: Message, command: CommandObject):
    coins = get_coins(msg)
    parts = (command.args or "").split()
    if len(parts) != 2:
        await msg.answer(
            "Формат: /coinflip <ставка> <орел|решка>\n"
            "Приклад: /coinflip 50 орел"
        )
        return

    bet, error = parse_bet(parts[0], coins)
    if error:
        await msg.answer(error)
        return

    choice = parts[1].lower()
    if choice not in ("орел", "решка"):
        await msg.answer("Вибери: орел або решка.")
        return

    uid = msg.from_user.id
    result = "орел" if random.random() < 0.5 else "решка"
    if choice == result:
        profit, note = with_luck(uid, bet)
        add_coins(uid, profit)
        await msg.answer(
            f"🪙 Випав {result}!\n🎉 Виграш! +{profit}{note}\n"
            f"Баланс: {coins_of(uid)}"
        )
    else:
        add_coins(uid, -bet)
        await msg.answer(
            f"🪙 Випав {result}!\n💥 Програш! -{bet}\n"
            f"Баланс: {coins_of(uid)}"
        )


@router.message(Command("slots"))
async def cmd_slots(msg: Message, command: CommandObject):
    coins = get_coins(msg)
    bet, error = parse_bet(command.args and command.args.strip(), coins)
    if error:
        await msg.answer(error)
        return

    uid = msg.from_user.id
    reels = [random.choice(SLOT_SYMBOLS) for _ in range(3)]
    unique = len(set(reels))
    note = ""

    if unique == 1:
        delta, note = with_luck(uid, bet * 9)
        text = f"🎉 ДЖЕКПОТ! х10 (+{delta})"
    elif unique == 2:
        delta = 0
        text = "😐 Дві однакові - ставка повернута"
    else:
        delta = -bet
        text = f"😢 Програш -{bet}"

    add_coins(uid, delta)
    await msg.answer(f"{' '.join(reels)}\n{text}{note}\nБаланс: {coins_of(uid)} 🪙")


def parse_roulette_choice(word: str):
    word = word.lower()
    if word in ("червоне", "червоний", "red", "r"):
        return "red", None
    if word in ("чорне", "чорний", "black", "b"):
        return "black", None
    if word in ("парне", "even"):
        return "even", None
    if word in ("непарне", "odd"):
        return "odd", None
    if word.isdigit() and 0 <= int(word) <= 36:
        return "number", int(word)
    return None


@router.message(Command("roulette"))
async def cmd_roulette(msg: Message, command: CommandObject):
    coins = get_coins(msg)
    parts = (command.args or "").split()
    if len(parts) != 2:
        await msg.answer(
            "Формат: /roulette <ставка> <на що>\n"
            "Приклади:\n/roulette 50 червоне\n/roulette 50 парне\n/roulette 20 17 (число 0-36)"
        )
        return

    bet, error = parse_bet(parts[0], coins)
    if error:
        await msg.answer(error)
        return
    choice = parse_roulette_choice(parts[1])
    if choice is None:
        await msg.answer("Став на: червоне, чорне, парне, непарне або число 0-36.")
        return

    uid = msg.from_user.id
    number = random.randint(0, 36)
    if number == 0:
        color = "🟢"
    elif number in RED_NUMBERS:
        color = "🔴"
    else:
        color = "⚫"

    kind, value = choice
    if kind == "red":
        win, mult = number in RED_NUMBERS, 1
    elif kind == "black":
        win, mult = number != 0 and number not in RED_NUMBERS, 1
    elif kind == "even":
        win, mult = number != 0 and number % 2 == 0, 1
    elif kind == "odd":
        win, mult = number % 2 == 1, 1
    else:
        win, mult = number == value, 35

    spin = f"🎡 Випало: {color} {number}\n"
    if win:
        profit, note = with_luck(uid, bet * mult)
        add_coins(uid, profit)
        await msg.answer(f"{spin}🎉 Виграш! +{profit}{note}\nБаланс: {coins_of(uid)} 🪙")
    else:
        add_coins(uid, -bet)
        await msg.answer(f"{spin}😢 Програш -{bet}\nБаланс: {coins_of(uid)} 🪙")


RANKS = ["2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K", "A"]
SUITS = ["♠", "♥", "♦", "♣"]
games = {}


def new_deck():
    deck = [(r, s) for r in RANKS for s in SUITS]
    random.shuffle(deck)
    return deck


def hand_value(hand) -> int:
    total, aces = 0, 0
    for rank, _ in hand:
        if rank in ("J", "Q", "K"):
            total += 10
        elif rank == "A":
            total += 11
            aces += 1
        else:
            total += int(rank)
    while total > 21 and aces:
        total -= 10
        aces -= 1
    return total


def show_hand(hand) -> str:
    return " ".join(f"{r}{s}" for r, s in hand)


def bj_table(game, hide_dealer: bool) -> str:
    if hide_dealer:
        dealer = f"{game['dealer'][0][0]}{game['dealer'][0][1]} 🂠"
        dealer_pts = "?"
    else:
        dealer = show_hand(game["dealer"])
        dealer_pts = hand_value(game["dealer"])
    return (
        f"🃏 Блекджек | ставка {game['bet']} 🪙\n\n"
        f"Дилер: {dealer} ({dealer_pts})\n"
        f"Ти: {show_hand(game['player'])} ({hand_value(game['player'])})"
    )


def bj_keyboard():
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="🃏 Взяти карту", callback_data="bj_hit"),
                InlineKeyboardButton(text="✋ Досить", callback_data="bj_stand"),
            ]
        ]
    )


def finish_blackjack(uid: int, natural: bool = False) -> str:
    game = games.pop(uid)
    bet, player, dealer, deck = game["bet"], game["player"], game["dealer"], game["deck"]
    pv = hand_value(player)

    if not natural and pv <= 21:
        while hand_value(dealer) < 17:
            dealer.append(deck.pop())
    dv = hand_value(dealer)

    note = ""
    if pv > 21:
        profit, result = -bet, "💥 Перебір! Ти програв"
    elif natural and dv != 21:
        profit, note = with_luck(uid, bet * 3 // 2)
        result = f"🎉 БЛЕКДЖЕК! +{profit}"
    elif dv > 21:
        profit, note = with_luck(uid, bet)
        result = f"🎉 У дилера перебір! +{profit}"
    elif pv > dv:
        profit, note = with_luck(uid, bet)
        result = f"🎉 Ти виграв! +{profit}"
    elif pv == dv:
        profit, result = 0, "😐 Нічия - ставка повернута"
    else:
        profit, result = -bet, "😢 Дилер виграв"

    if profit >= 0:
        add_coins(uid, bet + profit)

    game["bet"] = bet
    return f"{bj_table(game, hide_dealer=False)}\n\n{result}{note}\nБаланс: {coins_of(uid)} 🪙"


@router.message(Command("blackjack"))
async def cmd_blackjack(msg: Message, command: CommandObject):
    coins = get_coins(msg)
    uid = msg.from_user.id
    if uid in games:
        await msg.answer("У тебе вже є гра! Заверши її кнопками.")
        return
    bet, error = parse_bet(command.args and command.args.strip(), coins)
    if error:
        await msg.answer(error)
        return

    add_coins(uid, -bet)
    deck = new_deck()
    game = {
        "bet": bet,
        "deck": deck,
        "player": [deck.pop(), deck.pop()],
        "dealer": [deck.pop(), deck.pop()],
    }
    games[uid] = game

    if hand_value(game["player"]) == 21:
        await msg.answer(finish_blackjack(uid, natural=True))
        return
    await msg.answer(bj_table(game, hide_dealer=True), reply_markup=bj_keyboard())


@router.callback_query(F.data.in_({"bj_hit", "bj_stand"}))
async def bj_action(call: CallbackQuery):
    uid = call.from_user.id
    game = games.get(uid)
    if game is None:
        await call.answer("Ця гра вже завершена або вона не твоя.", show_alert=True)
        return

    if call.data == "bj_hit":
        game["player"].append(game["deck"].pop())
        if hand_value(game["player"]) < 21:
            await call.message.edit_text(
                bj_table(game, hide_dealer=True), reply_markup=bj_keyboard()
            )
            await call.answer()
            return

    await call.message.edit_text(finish_blackjack(uid))
    await call.answer()


async def main():
    bot = Bot(TOKEN)
    dp = Dispatcher()
    dp.include_router(router)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())