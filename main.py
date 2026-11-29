import asyncio
import os
from aiogram import Bot, Dispatcher
from cleaning_booking import router as cleaning_router

dp = Dispatcher()
dp.include_router(cleaning_router)


async def main():
    await dp.start_polling(bot)
