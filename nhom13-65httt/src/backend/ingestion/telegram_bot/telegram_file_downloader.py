import asyncio
import logging

TELEGRAM_FILE_DOWNLOAD_ATTEMPTS = 3
TELEGRAM_FILE_DOWNLOAD_READ_TIMEOUT = 120

logger = logging.getLogger(__name__)


async def _download_telegram_file(telegram_file, image_path: str) -> None:
    from telegram.error import TimedOut

    for attempt in range(TELEGRAM_FILE_DOWNLOAD_ATTEMPTS):
        try:
            downloaded_file = await telegram_file.get_file(
                read_timeout=30,
                connect_timeout=20,
            )
            await downloaded_file.download_to_drive(
                image_path,
                read_timeout=TELEGRAM_FILE_DOWNLOAD_READ_TIMEOUT,
                connect_timeout=20,
            )
            return
        except TimedOut:
            if attempt + 1 == TELEGRAM_FILE_DOWNLOAD_ATTEMPTS:
                raise
            delay = 2 ** attempt
            logger.warning(
                "Telegram timed out while downloading a receipt; retry %s/%s in %s seconds.",
                attempt + 1,
                TELEGRAM_FILE_DOWNLOAD_ATTEMPTS - 1,
                delay,
            )
            await asyncio.sleep(delay)
