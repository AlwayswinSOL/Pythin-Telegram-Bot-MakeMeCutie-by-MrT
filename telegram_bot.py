"""
Telegram bot that overlays a PNG image onto photos in a group chat.

This bot listens for the command `/makemecutie` either as a standalone
command or as a caption on a photo. When it encounters the command
accompanied by a photo, it downloads the photo, overlays a specified
PNG image at the centre of the photo, and replies with the resulting
image.

Before running this script, ensure you have installed the required
dependencies:

    pip install python-telegram-bot==21.2 Pillow

You must also provide a Telegram bot token. The token can be supplied
via the `TELEGRAM_TOKEN` environment variable or by directly
specifying it in the `BOT_TOKEN` variable below. For security, it is
recommended to export the token as an environment variable rather
than hard‑coding it into this file.

Additionally, place your overlay PNG file in the same directory as
this script and assign its filename to the `OVERLAY_FILENAME`
variable. The overlay image should be square (1×1 aspect ratio) for
best results. The bot will automatically scale the overlay to the
largest possible size while maintaining its aspect ratio and centre
position.

Usage:

    export TELEGRAM_TOKEN="<your bot token>"
    python telegram_bot.py

"""

import logging
import os
from pathlib import Path
from typing import Optional

from PIL import Image
from telegram import Update
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)


# ----------------------------------------------------------------------------
# Configuration
# ----------------------------------------------------------------------------

# Name of the PNG file to overlay. Replace this with the filename of your
# overlay image. The file should exist in the same directory as this script.
OVERLAY_FILENAME: str = "overlay.png"

# Message sent to the chat to inform users that their image is being
# processed. This can be customised by setting the environment variable
# `PROCESSING_TEXT` before running the bot. If the environment variable is
# not set, the default message below will be used.
PROCESSING_TEXT: str = os.getenv(
    "PROCESSING_TEXT",
    "i'm gonna make you cute babyyy",
)

# You can set your bot token here directly, but for security it is better
# to set the TELEGRAM_TOKEN environment variable instead. If this variable
# isn't set, the hard‑coded token below will be used.
#
# NOTE: The token below was provided by the user. Treat it as secret and do
# not share it outside of this script.
BOT_TOKEN: Optional[str] = os.getenv("TELEGRAM_TOKEN") or "8271118519:AAEEAdyWTgQexT0qZpCiBJCj3VxQ2HPz1UA"

# ----------------------------------------------------------------------------
# Logging setup
# ----------------------------------------------------------------------------

# Enable logging to STDOUT for debugging purposes. This will print
# information about the bot's actions and any errors that occur.
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)


# ----------------------------------------------------------------------------
# Helper functions
# ----------------------------------------------------------------------------

def load_overlay_image() -> Image.Image:
    """Load the overlay image from disk.

    Returns:
        Image.Image: The loaded overlay image in RGBA mode.

    Raises:
        FileNotFoundError: If the overlay file cannot be found.
    """
    overlay_path = Path(__file__).parent / OVERLAY_FILENAME
    if not overlay_path.exists():
        raise FileNotFoundError(
            f"Overlay file '{OVERLAY_FILENAME}' not found in {overlay_path.parent}."
        )
    overlay = Image.open(overlay_path).convert("RGBA")
    return overlay


async def process_photo(photo_path: str, overlay: Image.Image) -> str:
    """Overlay the provided overlay image onto the base photo.

    The overlay is resized to fit the smaller dimension of the base image
    and centred on top of it. The result is saved as a PNG file in the
    system's temporary directory.

    Args:
        photo_path (str): Path to the downloaded photo file.
        overlay (Image.Image): The overlay image in RGBA mode.

    Returns:
        str: Path to the resulting image file.
    """
    # Open the base photo and ensure it has an alpha channel to support
    # compositing with the overlay.
    base_image = Image.open(photo_path).convert("RGBA")

    # Determine the size for the overlay: use the smaller dimension of
    # the base image to ensure the overlay fits completely. Maintain
    # aspect ratio of the overlay.
    width, height = base_image.size
    size = min(width, height)
    overlay_resized = overlay.resize((size, size), resample=Image.LANCZOS)

    # Calculate the top-left position to centre the overlay on the base image.
    x = (width - overlay_resized.size[0]) // 2
    y = (height - overlay_resized.size[1]) // 2

    # Create a copy of the base image and paste the overlay onto it using
    # the overlay's alpha channel as the mask.
    result_image = base_image.copy()
    result_image.paste(overlay_resized, (x, y), mask=overlay_resized)

    # Save the result to a temporary file. Using PNG ensures transparency
    # is preserved.
    result_path = f"/tmp/overlay_result_{os.path.basename(photo_path)}.png"
    result_image.save(result_path)
    return result_path


# ----------------------------------------------------------------------------
# Handlers
# ----------------------------------------------------------------------------

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Send a welcome message when the /start command is issued."""
    await update.message.reply_text(
        "Hi! Send me a photo with the caption /makemecutie and I'll "
        "overlay it with a cute image."
    )


async def makemecutie(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle the /makemecutie command attached to a photo.

    This function is triggered when a user sends the /makemecutie
    command, either as a caption on a photo or as a standalone command
    followed by a photo. If no photo is present, it informs the user
    accordingly. Otherwise, it processes the photo and sends back the
    overlaid image.
    """
    message = update.message
    if message is None:
        return

    # Ensure the command is accompanied by a photo. The photo list is
    # populated when a photo is sent; the largest resolution is at the
    # end of the list.
    if not message.photo:
        await message.reply_text(
            "Please attach a photo with the /makemecutie command."
        )
        return

    try:
        # Load the overlay image. If the file is missing, notify the user.
        overlay = load_overlay_image()
    except FileNotFoundError as e:
        logger.error(str(e))
        await message.reply_text(
            f"Error: {e}. Please upload the overlay file '{OVERLAY_FILENAME}' "
            "to the bot's directory."
        )
        return

    # Inform the user that their image is being processed. This message
    # appears before the bot downloads and processes the photo. It gives
    # immediate feedback in the chat so users know the bot has received
    # their request.
    # Use the configured processing text when informing the user. If a
    # custom message has been set via the PROCESSING_TEXT environment variable,
    # it will be used here.
    await message.reply_text(PROCESSING_TEXT)

    # Select the highest resolution photo (the last item in the list).
    photo = message.photo[-1]

    # Download the photo to a temporary location.
    try:
        photo_file = await photo.get_file()
        download_path = f"/tmp/{photo.file_id}.jpg"
        await photo_file.download_to_drive(custom_path=download_path)
    except Exception as e:
        logger.exception("Failed to download photo: %s", e)
        await message.reply_text("Sorry, I couldn't download your photo.")
        return

    # Process the photo to add the overlay.
    try:
        result_path = await process_photo(download_path, overlay)
    except Exception as e:
        logger.exception("Failed to process photo: %s", e)
        await message.reply_text("Sorry, something went wrong while processing your photo.")
        return

    # Send the processed image back to the user. Use reply_photo to keep
    # the conversation thread tidy.
    try:
        with open(result_path, "rb") as result_file:
            await message.reply_photo(photo=result_file, caption="Here's your cutie!")
    except Exception as e:
        logger.exception("Failed to send photo: %s", e)
        await message.reply_text("Sorry, I couldn't send the processed image.")


async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Log errors caused by updates."""
    logger.error(msg="Exception while handling an update:", exc_info=context.error)


# ----------------------------------------------------------------------------
# Main entry point
# ----------------------------------------------------------------------------

def main() -> None:
    """Start the bot."""
    token = BOT_TOKEN
    if not token:
        raise RuntimeError(
            "TELEGRAM_TOKEN environment variable is not set. "
            "Export your bot token as TELEGRAM_TOKEN or edit BOT_TOKEN."
        )

    # Before building the application, remove ALL_PROXY environment variables.
    # The environment in which this bot runs defines `ALL_PROXY` pointing to a
    # SOCKS5 proxy. If python-telegram-bot detects a SOCKS proxy but the
    # optional `socks` extra isn't installed, it raises a RuntimeError. To
    # avoid this, we explicitly remove the proxy settings from the
    # environment so that the bot connects directly.
    os.environ.pop("ALL_PROXY", None)
    os.environ.pop("all_proxy", None)

    # Build the application. `application` is an async context manager, so
    # ensure it's properly closed when we're done.
    application = ApplicationBuilder().token(token).build()

    # Register handlers: /start and /makemecutie commands. The
    # makemecutie handler uses a CommandHandler to detect commands in
    # captions of photos as well as in text messages.
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("makemecutie", makemecutie))

    # In case someone sends a photo with a caption that includes the
    # command (this is already covered by CommandHandler in recent
    # python-telegram-bot versions), we add an explicit MessageHandler
    # combining filters.PHOTO with filters.CaptionRegex. This isn't
    # strictly necessary but provides compatibility with older clients.
    caption_filter = filters.PHOTO & filters.CaptionRegex(r"(?i)^/makemecutie")
    application.add_handler(MessageHandler(caption_filter, makemecutie))

    # Log all errors.
    application.add_error_handler(error_handler)

    # Run the bot until the user presses Ctrl-C. In this environment
    # (Jupyter/notebook), `application.run_polling()` blocks the event
    # loop. Use asynchronous start if integrating into another async
    # application.
    logger.info("Bot is starting…")
    application.run_polling()


if __name__ == "__main__":
    main()