import asyncio
import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from core.database import Database
from core.interaction_tracker import tracker, classify
from config.settings import DB_PATH

async def test():
    print("Testing interaction tracker...")
    db = Database(DB_PATH)
    await db.connect()
    await tracker.attach(db, start_writer=False)

    # Test record sample interactions
    e1 = await tracker.record(12345, "buyer_andi", "Andi Santoso", "command", "/start")
    e2 = await tracker.record(12345, "buyer_andi", "Andi Santoso", "callback", "menu:browse")
    e3 = await tracker.record(12345, "buyer_andi", "Andi Santoso", "callback", "cat:ai")
    e4 = await tracker.record(12345, "buyer_andi", "Andi Santoso", "callback", "prod:1:ai")
    e5 = await tracker.record(12345, "buyer_andi", "Andi Santoso", "callback", "buy:1:1")
    e6 = await tracker.record(12345, "buyer_andi", "Andi Santoso", "callback", "pay_method:1:qris")
    e7 = await tracker.record(12345, "buyer_andi", "Andi Santoso", "callback", "paid:1")

    e_budi = await tracker.record(99991, "budi_gaming", "Budi", "command", "/start prod_1")

    await tracker.flush()
    print("Sample events recorded & flushed.")

    # Test summary for multiple ranges
    for r in ["1h", "today", "24h", "7d", "all"]:
        summary = await tracker.get_summary(r)
        tot = summary["kpi"]["total_interactions"]
        usr = summary["kpi"]["unique_users"]
        feats = len(summary["features"])
        print(f"Range {r}: total={tot}, users={usr}, features={feats}")
        assert tot >= 8, f"Expected total >= 8 for {r}, got {tot}"

    # Test journey
    journey = await tracker.get_user_journey(12345)
    tot_j = journey["total_interactions"]
    print(f"User 12345 journey: actions={tot_j}, favs={len(journey['favorites'])}")
    assert tot_j >= 7

    # Test CSV export
    csv_out = await tracker.export_csv("today")
    print(f"CSV exported: {len(csv_out.splitlines())} lines")
    assert "waktu_wib" in csv_out

    # Test Telegram screen renderers
    from bots.stock_bot.interaction_handlers import (
        render_summary, render_features, render_funnel, render_hours,
        render_products, render_users, render_journey, render_live
    )
    s_txt = render_summary(summary)
    f_txt = render_features(summary)
    fn_txt = render_funnel(summary)
    h_txt = render_hours(summary)
    p_txt = render_products(summary)
    u_txt = render_users(summary)
    j_txt = render_journey(journey)
    l_txt = render_live()
    print("All 8 Telegram screen renderers completed without error.")
    print("--- Sample Summary Screen Preview ---")
    print(s_txt[:400] + "...")

    # Test Dashboard API routes
    from dashboard.app import Dashboard
    from core.orchestrator import Orchestrator
    from aiohttp.test_utils import TestClient, TestServer

    orch = Orchestrator(db)
    dash = Dashboard(db, orch)
    client = TestClient(TestServer(dash.app))
    await client.start_server()

    # 1. Test summary endpoint
    resp = await client.get("/api/interactions/summary?range=today")
    assert resp.status == 200, f"Summary status {resp.status}"
    data = await resp.json()
    assert "kpi" in data, "Missing kpi"
    assert "features" in data, "Missing features"
    assert "funnel" in data, "Missing funnel"
    print(f"API /summary OK: {data['kpi']['total_interactions']} interactions")

    # 2. Test events endpoint
    resp = await client.get("/api/interactions/events")
    assert resp.status == 200
    ev_data = await resp.json()
    assert "events" in ev_data
    print(f"API /events OK: {len(ev_data['events'])} events")

    # 3. Test user journey endpoint
    resp = await client.get("/api/interactions/user/12345")
    assert resp.status == 200
    u_data = await resp.json()
    assert u_data["user_id"] == 12345
    print(f"API /user/12345 OK: {u_data['total_interactions']} actions")

    # 4. Test export endpoint
    resp = await client.get("/api/interactions/export?range=today")
    assert resp.status == 200
    csv_text = await resp.text()
    assert "waktu_wib" in csv_text
    print(f"API /export OK: {len(csv_text.splitlines())} lines")

    await client.close()
    await db.close()
    print("\n✅ ALL INTERACTION & DASHBOARD TESTS PASSED SUCCESSFULLY!")

if __name__ == "__main__":
    asyncio.run(test())
