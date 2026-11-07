import asyncio
import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout.reconfigure(encoding='utf-8')
from unittest.mock import AsyncMock, MagicMock
from aiogram.types import CallbackQuery, Message
from core.database import Database
from core.engine import OrderEngine
from core.orchestrator import Orchestrator
import bots.order_bot.handlers as handlers

async def run_tests():
    db = Database("data/dropship.db")
    await db.connect()
    engine = OrderEngine(db)
    orchestrator = Orchestrator(db)
    mock_bot = MagicMock()
    mock_bot.send_message = AsyncMock()
    handlers.setup(db, engine, orchestrator, mock_bot)

    test_user_id = 99912345
    print("--- 1. Testing create_and_send_topup_flow (quick nominal) ---")
    mock_callback = MagicMock(spec=CallbackQuery)
    mock_callback.from_user = MagicMock()
    mock_callback.from_user.id = test_user_id
    mock_callback.from_user.username = "tester"
    mock_callback.from_user.first_name = "Tester"
    mock_callback.message = MagicMock(spec=Message)
    mock_callback.message.edit_text = AsyncMock()
    mock_callback.message.answer = AsyncMock()
    mock_callback.bot = mock_bot

    await handlers.create_and_send_topup_flow(mock_callback, test_user_id, 50000)
    assert mock_callback.message.edit_text.called or mock_callback.message.answer.called
    print("✅ create_and_send_topup_flow succeeded without NameError!")

    print("\n--- 2. Testing user_topup_sessions validations ---")
    handlers.user_topup_sessions[test_user_id] = {"action": "custom_topup"}

    # Test invalid format: "1.5"
    msg_float = MagicMock()
    msg_float.from_user.id = test_user_id
    msg_float.from_user.first_name = "Tester"
    msg_float.text = "1.5"
    msg_float.answer = AsyncMock()
    await handlers.handle_user_text_message(msg_float)
    assert "tidak valid" in msg_float.answer.call_args[0][0]
    print("✅ '1.5' in top-up session correctly rejected with format warning.")

    # Test invalid format: "$%^>{}"
    msg_sym = MagicMock()
    msg_sym.from_user.id = test_user_id
    msg_sym.from_user.first_name = "Tester"
    msg_sym.text = "$%^>{}"
    msg_sym.answer = AsyncMock()
    await handlers.handle_user_text_message(msg_sym)
    assert "tidak valid" in msg_sym.answer.call_args[0][0]
    print("✅ '$%^>{}' in top-up session correctly rejected.")

    # Test below min limit: "1000"
    msg_low = MagicMock()
    msg_low.from_user.id = test_user_id
    msg_low.from_user.first_name = "Tester"
    msg_low.text = "1000"
    msg_low.answer = AsyncMock()
    await handlers.handle_user_text_message(msg_low)
    assert "minimal adalah" in msg_low.answer.call_args[0][0]
    print("✅ '1000' in top-up session correctly rejected with min limit warning.")

    # Test above max limit: "999999999999"
    msg_high = MagicMock()
    msg_high.from_user.id = test_user_id
    msg_high.from_user.first_name = "Tester"
    msg_high.text = "999999999999"
    msg_high.answer = AsyncMock()
    await handlers.handle_user_text_message(msg_high)
    assert "melebihi batas limit" in msg_high.answer.call_args[0][0]
    print("✅ '999999999999' in top-up session correctly rejected with max limit warning.")

    # Test valid formatted nominal: "Rp 50.000"
    msg_valid = MagicMock(spec=Message)
    msg_valid.from_user = MagicMock()
    msg_valid.from_user.id = test_user_id
    msg_valid.from_user.username = "tester"
    msg_valid.from_user.first_name = "Tester"
    msg_valid.text = "Rp 50.000"
    msg_valid.answer = AsyncMock()
    msg_valid.bot = mock_bot
    await handlers.handle_user_text_message(msg_valid)
    assert test_user_id not in handlers.user_topup_sessions
    assert msg_valid.answer.called
    print("✅ 'Rp 50.000' in top-up session correctly processed!")

    print("\n--- 3. Testing user_custom_qty_sessions validations ---")
    products = await db.get_all_products()
    test_prod = products[0]
    handlers.user_custom_qty_sessions[test_user_id] = test_prod.id

    # Test float in qty: "1.5"
    msg_qty_float = MagicMock()
    msg_qty_float.from_user.id = test_user_id
    msg_qty_float.from_user.first_name = "Tester"
    msg_qty_float.text = "1.5"
    msg_qty_float.answer = AsyncMock()
    await handlers.handle_user_text_message(msg_qty_float)
    assert "angka bulat positif" in msg_qty_float.answer.call_args[0][0]
    print("✅ '1.5' in custom qty session correctly rejected.")

    # Test question mark: "?"
    msg_qty_q = MagicMock()
    msg_qty_q.from_user.id = test_user_id
    msg_qty_q.from_user.first_name = "Tester"
    msg_qty_q.text = "?"
    msg_qty_q.answer = AsyncMock()
    await handlers.handle_user_text_message(msg_qty_q)
    assert "angka bulat positif" in msg_qty_q.answer.call_args[0][0]
    print("✅ '?' in custom qty session correctly rejected.")

    # Test zero: "0"
    msg_qty_zero = MagicMock()
    msg_qty_zero.from_user.id = test_user_id
    msg_qty_zero.from_user.first_name = "Tester"
    msg_qty_zero.text = "0"
    msg_qty_zero.answer = AsyncMock()
    await handlers.handle_user_text_message(msg_qty_zero)
    assert "minimal pembelian adalah" in msg_qty_zero.answer.call_args[0][0]
    print("✅ '0' in custom qty session correctly rejected.")

    # Test exceeds stock: "99999999"
    msg_qty_huge = MagicMock()
    msg_qty_huge.from_user.id = test_user_id
    msg_qty_huge.from_user.first_name = "Tester"
    msg_qty_huge.text = "99999999"
    msg_qty_huge.answer = AsyncMock()
    await handlers.handle_user_text_message(msg_qty_huge)
    assert "Stok Tidak Cukup" in msg_qty_huge.answer.call_args[0][0] or "Batas Maksimal Pembelian" in msg_qty_huge.answer.call_args[0][0]
    print("✅ '99999999' in custom qty session correctly rejected with limit warning.")

    print("\n--- 4. Testing fallback when user sends text outside sessions ---")
    handlers.user_custom_qty_sessions.pop(test_user_id, None)
    handlers.user_topup_sessions.pop(test_user_id, None)
    msg_random = MagicMock()
    msg_random.from_user.id = test_user_id
    msg_random.from_user.first_name = "Tester"
    msg_random.text = "Lahh botnya mana"
    msg_random.answer = AsyncMock()
    await handlers.handle_user_text_message(msg_random)
    assert "Halo" in msg_random.answer.call_args[0][0]
    print("✅ Bot ALWAYS answers when user sends text outside any session!")

    await db.close()
    print("\n🎉 ALL TESTS PASSED SUCCESSFULLY!")

if __name__ == "__main__":
    asyncio.run(run_tests())
