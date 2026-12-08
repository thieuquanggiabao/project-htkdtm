from __future__ import annotations

import asyncio
import logging
import tempfile
from pathlib import Path
from typing import Any, Awaitable, Callable, TYPE_CHECKING

from sqlalchemy.exc import SQLAlchemyError
import pytesseract

from .telegram_file_downloader import _download_telegram_file

if TYPE_CHECKING:
    from telegram import Update
    from telegram.ext import ContextTypes

logger = logging.getLogger(__name__)

ImageProcessor = Callable[[str, int, str], dict[str, Any]]
ResponseFormatter = Callable[[dict[str, Any], int], str]
UpdateHandler = Callable[[Any, Any], Awaitable[None]]


def create_start_handler(allowed_chat_id: int) -> UpdateHandler:
    async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat and update.effective_chat.id == allowed_chat_id:
            await update.message.reply_text(
                "Xin chào! Hãy gửi ảnh biên lai, tôi sẽ trích xuất và ghi nhận giao dịch."
            )

    return start_cmd


def create_photo_handler(
    allowed_chat_id: int,
    process_image: ImageProcessor,
    format_response: ResponseFormatter,
) -> UpdateHandler:
    from telegram.error import TelegramError, TimedOut
    from telegram.ext import ContextTypes

    async def photo_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not update.effective_chat or update.effective_chat.id != allowed_chat_id:
            return

        message = update.effective_message
        if not message:
            return
        telegram_file = message.photo[-1] if message.photo else message.document
        if not telegram_file:
            return
        if telegram_file.file_size and telegram_file.file_size > 10 * 1024 * 1024:
            await message.reply_text("Ảnh quá lớn; vui lòng gửi ảnh nhỏ hơn 10 MB.")
            return

        with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tmp:
            image_path = tmp.name
        try:
            await _download_telegram_file(telegram_file, image_path)
            result = await asyncio.to_thread(
                process_image,
                telegram_file.file_id,
                update.effective_chat.id,
                image_path,
            )
            await message.reply_text(format_response(result, message.message_id))
        except TimedOut:
            logger.exception("Telegram timed out while downloading the receipt.")
            await message.reply_text(
                f"Ảnh trong tin nhắn #{message.message_id}: "
                "Tải ảnh từ Telegram bị quá thời gian chờ. Vui lòng thử gửi lại sau."
            )
        except (
            OSError,
            RuntimeError,
            ValueError,
            SQLAlchemyError,
            pytesseract.TesseractError,
            TelegramError,
        ):
            logger.exception("Không thể xử lý ảnh biên lai Telegram.")
            await message.reply_text(
                f"Ảnh trong tin nhắn #{message.message_id}: "
                "Xử lý thất bại; chưa thể xác nhận hoặc ghi nhận giao dịch. "
                "Vui lòng kiểm tra log backend hoặc thử lại với ảnh rõ hơn."
            )
        finally:
            Path(image_path).unlink(missing_ok=True)

    return photo_handler
