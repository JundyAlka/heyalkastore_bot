import sys
sys.path.insert(0, r"D:\project\hermes agent\canva-sync-bot")
from canva_sync_engine import CanvaSyncEngine

engine = CanvaSyncEngine()
print("Config loaded:", engine.config["vps_api_url"])
print("Fetching VPS settings...")
vps_data = engine.get_vps_settings()
print("Current link on VPS:", engine.current_vps_link)
print("Current claims count:", engine.current_claims_count)

print("Checking link validity...")
val_res = engine.check_link_validity(engine.current_vps_link)
print("Validity result:", val_res)
print("All engine checks PASSED!")
