import os
import time
import asyncio
import aiohttp

from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
)

BOT_TOKEN = os.getenv("BOT_TOKEN")
ADMIN_CHAT_ID = int(os.getenv("ADMIN_CHAT_ID", "0"))

coins = set()
last_alert = {}

BINANCE = "https://api.binance.com"


async def get_id(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        f"رقم حسابك في تيليغرام: {update.effective_chat.id}"
    )


async def allowed(update):
    if ADMIN_CHAT_ID == 0:
        await update.message.reply_text("إعداد الحساب لم يكتمل بعد.")
        return False

    if update.effective_chat.id != ADMIN_CHAT_ID:
        await update.message.reply_text("غير مصرح لك باستخدام البوت.")
        return False

    return True


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await allowed(update):
        return

    await update.message.reply_text(
        "أهلاً بك في صائد السيولة.\n"
        "الأوامر:\n"
        "/add BTCUSDT - إضافة عملة\n"
        "/remove BTCUSDT - حذف عملة\n"
        "/list - عرض العملات"
    )


async def add_coin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await allowed(update):
        return

    if not context.args:
        await update.message.reply_text("اكتب: /add BTCUSDT")
        return

    symbol = context.args[0].upper()

    if not symbol.endswith("USDT"):
        await update.message.reply_text("حالياً نقبل أزواج USDT فقط.")
        return

    coins.add(symbol)
    await update.message.reply_text(f"تمت إضافة {symbol} للمراقبة.")


async def remove_coin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await allowed(update):
        return

    if not context.args:
        await update.message.reply_text("اكتب: /remove BTCUSDT")
        return

    symbol = context.args[0].upper()
    coins.discard(symbol)

    await update.message.reply_text(f"تم حذف {symbol} من القائمة.")


async def list_coins(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await allowed(update):
        return

    if not coins:
        await update.message.reply_text("قائمة العملات فارغة.")
        return

    await update.message.reply_text(
        "العملات تحت المراقبة:\n" + "\n".join(sorted(coins))
    )


async def check_coin(session, symbol):
    try:
        async with session.get(
            f"{BINANCE}/api/v3/depth",
            params={"symbol": symbol, "limit": 20}
        ) as response:
            if response.status != 200:
                return None
            book = await response.json()

        async with session.get(
            f"{BINANCE}/api/v3/aggTrades",
            params={"symbol": symbol, "limit": 100}
        ) as response:
            if response.status != 200:
                return None
            trades = await response.json()

        bids = sum(float(p) * float(q) for p, q in book["bids"])
        asks = sum(float(p) * float(q) for p, q in book["asks"])

        buys = sum(
            float(t["p"]) * float(t["q"])
            for t in trades if not t["m"]
        )
        sells = sum(
            float(t["p"]) * float(t["q"])
            for t in trades if t["m"]
        )

        total = buys + sells
        if asks == 0 or total == 0:
            return None

        book_ratio = bids / asks
        buy_ratio = buys / total

        if book_ratio >= 1.8 and buy_ratio >= 0.65:
            return (
                f"إشارة ضغط شراء محتملة: {symbol}\n"
                f"قوة طلبات الشراء: {book_ratio:.2f}\n"
                f"نسبة الصفقات الشرائية: {buy_ratio * 100:.1f}%\n"
                "هذه إشارة مراقبة وليست ضماناً لصعود السعر."
            )

    except Exception as error:
        print(f"{symbol}: {error}")

    return None


async def scan(context: ContextTypes.DEFAULT_TYPE):
    if ADMIN_CHAT_ID == 0 or not coins:
        return

    timeout = aiohttp.ClientTimeout(total=15)

    async with aiohttp.ClientSession(timeout=timeout) as session:
        for symbol in list(coins):
            signal = await check_coin(session, symbol)

            if signal:
                now = time.time()

                if now - last_alert.get(symbol, 0) >= 600:
                    await context.bot.send_message(
                        chat_id=ADMIN_CHAT_ID,
                        text=signal
                    )
                    last_alert[symbol] = now

            await asyncio.sleep(1)


def main():
    if not BOT_TOKEN:
        raise ValueError("BOT_TOKEN غير مضبوط")

    app = Application.builder().token(BOT_TOKEN).build()

    app.add_handler(CommandHandler("id", get_id))
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("add", add_coin))
    app.add_handler(CommandHandler("remove", remove_coin))
    app.add_handler(CommandHandler("list", list_coins))

    app.job_queue.run_repeating(scan, interval=45, first=10)

    print("صائد السيولة بدأ العمل")
    app.run_polling()


if __name__ == "__main__":
    main()
