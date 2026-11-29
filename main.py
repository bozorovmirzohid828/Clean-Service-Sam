import asyncio
import logging
import os
from aiogram import Bot, Dispatcher
from cleaning_booking import router as cleaning_router

logging.basicConfig(level=logging.INFO)

dp = Dispatcher()
dp.include_router(cleaning_router)


async def main() -> None:
    token = os.getenv("BOT_TOKEN")
    if not token:
        raise RuntimeError("BOT_TOKEN environment variable is not set")

    bot = Bot(token=token)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
