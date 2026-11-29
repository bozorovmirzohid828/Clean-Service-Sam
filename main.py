import asyncio
import logging
import os
from aiogram import Bot, Dispatcher
from aiohttp import web
from cleaning_booking import router as cleaning_router

logging.basicConfig(level=logging.INFO)

dp = Dispatcher()
dp.include_router(cleaning_router)


async def health_handler(request: web.Request) -> web.Response:
    return web.Response(text="OK")


async def start_http_server() -> web.AppRunner:
    port = int(os.getenv("PORT", "10000"))
    app = web.Application()
    app.router.add_get("/", health_handler)
    app.router.add_get("/health", health_handler)

    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()
    logging.info("HTTP health server listening on 0.0.0.0:%s", port)
    return runner


async def main() -> None:
    token = os.getenv("BOT_TOKEN")
    if not token:
        raise RuntimeError("BOT_TOKEN environment variable is not set")

    bot = Bot(token=token)
    runner = await start_http_server()

    try:
        await dp.start_polling(bot)
    finally:
        await runner.cleanup()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
