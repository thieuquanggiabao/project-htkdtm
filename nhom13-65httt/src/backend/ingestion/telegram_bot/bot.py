import logging
import os

from etl_pipeline.pipeline_runner import ETLPipelineRunner
from .ocr_engine import ReceiptOCREngine
from .receipt_processor import TelegramReceiptProcessor
from .receipt_response_formatter import format_receipt_response
from .telegram_file_downloader import (
    TELEGRAM_FILE_DOWNLOAD_ATTEMPTS,
    TELEGRAM_FILE_DOWNLOAD_READ_TIMEOUT,
    _download_telegram_file,
)
from .telegram_handlers import create_photo_handler, create_start_handler


class FinanceTelegramBot:
    """Telegram Bot tiếp nhận ảnh biên lai, chạy OCR, khử trùng và nạp vào PostgreSQL."""

    def __init__(self):
        self.token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
        chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
        try:
            self.allowed_chat_id = int(chat_id) if chat_id else None
        except ValueError as exc:
            raise ValueError("TELEGRAM_CHAT_ID phải là chat ID dạng số.") from exc
        self.user_id = int(os.getenv("TELEGRAM_USER_ID", "1"))
        if self.user_id < 1:
            raise ValueError("TELEGRAM_USER_ID phải là số nguyên dương.")
        self.ocr_engine = ReceiptOCREngine()
        self.etl_runner = ETLPipelineRunner()
        self.receipt_processor = TelegramReceiptProcessor(
            user_id=self.user_id,
            ocr_engine=self.ocr_engine,
            etl_runner=self.etl_runner,
        )

    def is_configured(self) -> bool:
        token = self.token.lower()
        return bool(token and "placeholder" not in token and not token.startswith("your_"))

    def handle_receipt_image(self, file_id: str, chat_id: int, local_image_path: str) -> dict:
        """Chuyển ảnh đã tải xuống cho luồng xử lý OCR và ETL."""
        return self.receipt_processor.handle_image(file_id, chat_id, local_image_path)

    @staticmethod
    def format_receipt_response(result: dict, message_id: int) -> str:
        return format_receipt_response(result, message_id)

    def start_polling(self):
        """Khởi động bot; chỉ xử lý ảnh từ TELEGRAM_CHAT_ID đã cấu hình."""
        if not self.is_configured():
            raise RuntimeError("Cần cấu hình TELEGRAM_BOT_TOKEN trước khi chạy bot.")
        if self.allowed_chat_id is None:
            raise RuntimeError("Cần cấu hình TELEGRAM_CHAT_ID để giới hạn người gửi được phép.")

        from telegram.ext import ApplicationBuilder, CommandHandler, MessageHandler, filters

        app = (
            ApplicationBuilder()
            .token(self.token)
            .build()
        )
        app.add_handler(CommandHandler("start", create_start_handler(self.allowed_chat_id)))
        app.add_handler(
            MessageHandler(
                filters.PHOTO | filters.Document.IMAGE,
                create_photo_handler(
                    self.allowed_chat_id,
                    self.handle_receipt_image,
                    self.format_receipt_response,
                ),
            )
        )
        app.run_polling()


def main():
    logging.basicConfig(level=logging.INFO)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    FinanceTelegramBot().start_polling()


if __name__ == "__main__":
    main()
