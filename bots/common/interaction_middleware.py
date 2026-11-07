"""
Aiogram outer middleware that reports every buyer action in the Store Bot
to the InteractionTracker. Capture is fire-and-forget so handler latency
is never affected, and any tracker failure is isolated from the bot flow.
"""
import logging
from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject

from core.interaction_tracker import tracker

logger = logging.getLogger("dropship.interactions")


class InteractionMiddleware(BaseMiddleware):
    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        try:
            tracker.capture(event)
        except Exception as e:
            logger.debug(f"Interaction capture skipped: {e}")
        return await handler(event, data)
