import asyncio
import logging
import os
import tempfile
from pathlib import Path

from sqlalchemy.exc import SQLAlchemyError
import pytesseract

from etl_pipeline.pipeline_runner import ETLPipelineRunner
from .ocr_engine import ReceiptOCREngine
from .receipt_processor import TelegramReceiptProcessor

logger = logging.getLogger(__name__)

TELEGRAM_FILE_DOWNLOAD_ATTEMPTS = 3
TELEGRAM_FILE_DOWNLOAD_READ_TIMEOUT = 120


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
        image_ref = f"Ảnh trong tin nhắn #{message_id}"

        def display_value(value, fallback: str) -> str:
            return str(value).strip() if value is not None and str(value).strip() else fallback

        def receipt_details(extracted: dict) -> str:
            return (
                f"Mã giao dịch: {display_value(extracted.get('reference_code'), 'Chưa rõ')}\n"
                f"Đơn vị/cửa hàng: {display_value(extracted.get('merchant'), 'Chưa rõ')}\n"
                f"Tài khoản người gửi: {display_value(extracted.get('sender_account_number'), 'Chưa rõ')}\n"
                f"Tài khoản người nhận: {display_value(extracted.get('receiver_account_number'), 'Chưa rõ')}\n"
                f"Tài khoản chưa rõ vai trò: {display_value(extracted.get('unassigned_account_number'), 'Chưa rõ')}\n"
                f"Ngân hàng gửi: {display_value(extracted.get('sender_bank_name'), 'Chưa rõ')}\n"
                f"Ngân hàng nhận: {display_value(extracted.get('receiver_bank_name'), 'Chưa rõ')}\n"
                f"Ngân hàng chưa rõ vai trò: {display_value(extracted.get('unassigned_bank_name'), 'Chưa rõ')}\n"
                f"Loại giao dịch: {display_value(extracted.get('transaction_type'), 'Chưa rõ')}\n"
                f"Nội dung/lời nhắn: {display_value(extracted.get('transaction_message'), 'Không có/không nhận diện được')}"
            )

        if result["status"] == "success":
            extracted = result["extracted"]
            status_labels = {
                "SUCCESS": "Thành công (theo nội dung nhận diện trên ảnh)",
                "UNKNOWN": "Không xác định được từ ảnh",
            }
            transaction_status = status_labels.get(
                extracted.get("transaction_status", "UNKNOWN"),
                "Không xác định được từ ảnh",
            )
            header = "✅ ĐÃ GHI NHẬN VÀO HỆ THỐNG"
            if extracted.get("transaction_status") == "UNKNOWN":
                header = "⚠️ ĐÃ GHI NHẬN BIÊN LAI; TRẠNG THÁI CHƯA XÁC ĐỊNH"
            return (
                f"{image_ref}: {header}\n"
                f"Trạng thái trên ảnh: {transaction_status}\n"
                f"Số tiền: {extracted['amount']:,.0f} VND\n"
                f"Ngày: {display_value(extracted.get('date'), 'Chưa nhận diện được từ ảnh')}\n"
                f"Giờ: {display_value(extracted.get('time'), 'Chưa nhận diện được từ ảnh')}\n"
                f"{receipt_details(extracted)}"
            )

        if result["status"] == "receipt_failed":
            extracted = result["extracted"]
            return (
                f"❌ {image_ref}: ẢNH THỂ HIỆN GIAO DỊCH THẤT BẠI\n"
                "Không ghi giao dịch này vào hệ thống.\n"
                f"Số tiền nhận diện: {extracted['amount']:,.0f} VND\n"
                f"Ngày: {display_value(extracted.get('date'), 'Chưa nhận diện được từ ảnh')}\n"
                f"Giờ: {display_value(extracted.get('time'), 'Chưa nhận diện được từ ảnh')}\n"
                f"{receipt_details(extracted)}"
            )

        if result["status"] == "duplicate":
            response = f"ℹ️ {image_ref}: {result['message']}"
            if result.get("extracted"):
                response += f"\n{receipt_details(result['extracted'])}"
            return response
        response = f"⚠️ {image_ref}: Không ghi nhận được giao dịch. {result['message']}"
        if result.get("extracted"):
            response += f"\n{receipt_details(result['extracted'])}"
        return response

    def start_polling(self):
        """Khởi động bot; chỉ xử lý ảnh từ TELEGRAM_CHAT_ID đã cấu hình."""
        if not self.is_configured():
            raise RuntimeError("Cần cấu hình TELEGRAM_BOT_TOKEN trước khi chạy bot.")
        if self.allowed_chat_id is None:
            raise RuntimeError("Cần cấu hình TELEGRAM_CHAT_ID để giới hạn người gửi được phép.")

        from telegram import Update
        from telegram.error import TelegramError, TimedOut
        from telegram.ext import ApplicationBuilder, CommandHandler, ContextTypes, MessageHandler, filters

        async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
            if update.effective_chat and update.effective_chat.id == self.allowed_chat_id:
                await update.message.reply_text(
                    "Xin chào! Hãy gửi ảnh biên lai, tôi sẽ trích xuất và ghi nhận giao dịch."
                )

        async def photo_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
            if not update.effective_chat or update.effective_chat.id != self.allowed_chat_id:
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
                    self.handle_receipt_image,
                    telegram_file.file_id,
                    update.effective_chat.id,
                    image_path,
                )
                await message.reply_text(
                    self.format_receipt_response(result, message.message_id)
                )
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

        app = (
            ApplicationBuilder()
            .token(self.token)
            .build()
        )
        app.add_handler(CommandHandler("start", start_cmd))
        app.add_handler(MessageHandler(filters.PHOTO | filters.Document.IMAGE, photo_handler))
        app.run_polling()


def main():
    logging.basicConfig(level=logging.INFO)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    FinanceTelegramBot().start_polling()


if __name__ == "__main__":
    main()
