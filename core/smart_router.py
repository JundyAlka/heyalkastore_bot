"""
Smart Multi-Supplier Router & Dynamic Failover System.
Automatically clusters equivalent products across suppliers (DigitalCore, Prime Digital, Blaze OTT),
prioritizes the lowest supplier cost (cheapest modal/HPP), and automatically activates the substitute
product if the cheapest supplier goes out of stock (seamless auto-failover).
"""
import re
import logging
from typing import Optional
from core.database import Database
from core.models import Product

logger = logging.getLogger("dropship.smart_router")

# Global in-memory log of recent failover actions
RECENT_FAILOVERS: list[dict] = []


def extract_canonical_key(name: str, duration: str = "", category: str = "") -> str:
    """
    Extract a canonical product grouping key from a product name, duration, and category.
    Examples:
      - 'Lovable Pro Lite 12 Months' -> 'lovable_12m'
      - 'Lovable Lite Pro 12m Account' -> 'lovable_12m'
      - 'Duolingo Super 12 Months' -> 'duolingo_12m'
      - 'Duolingo Super 12M' -> 'duolingo_12m'
      - 'Coursera Premium 12 Months' -> 'coursera_12m'
      - 'Coursera Premium 12M (3DW)' -> 'coursera_12m'
      - 'YouTube Premium 3 Months' -> 'youtube_3m'
      - 'Youtube 3M Redeem Link' -> 'youtube_3m'
      - 'NordVpn Basic 3 Months' -> 'nordvpn_3m'
      - 'Nord VPN 3m (FW)' -> 'nordvpn_3m'
      - 'SurfShark Vpn 2M Coupon' -> 'surfshark_2m'
      - 'Figma Edu 2Year (1MW)' -> 'figma_24m'
    """
    n = (name or "").lower().strip()
    dur_str = (duration or "").lower().strip()

    # Determine core brand/service
    brand = "other"
    if "chatgpt" in n or "gpt-4" in n or "gpt" in n:
        brand = "chatgpt"
    elif "claude" in n:
        brand = "claude"
    elif "gemini" in n:
        brand = "gemini"
    elif "lovable" in n:
        brand = "lovable"
    elif "perplexity" in n:
        brand = "perplexity"
    elif "elevenlabs" in n or "eleven" in n:
        brand = "elevenlabs"
    elif "midjourney" in n:
        brand = "midjourney"
    elif "muse" in n:
        brand = "muse_ai"
    elif "magic patterns" in n:
        brand = "magic_patterns"
    elif "youtube" in n:
        brand = "youtube"
    elif "netflix" in n:
        brand = "netflix"
    elif "spotify" in n:
        brand = "spotify"
    elif "disney" in n:
        brand = "disney"
    elif "duolingo" in n:
        brand = "duolingo"
    elif "coursera" in n:
        brand = "coursera"
    elif "canva" in n:
        brand = "canva"
    elif "figma" in n:
        brand = "figma"
    elif "adobe" in n:
        brand = "adobe"
    elif "notion" in n:
        brand = "notion"
    elif "linear" in n:
        brand = "linear"
    elif "outlook" in n or "mails" in n or "email" in n:
        brand = "email_outlook"
    elif "linkedin" in n:
        brand = "linkedin"
    elif "telegram" in n and "unfreeze" in n:
        brand = "telegram_unfreeze"
    elif "nord" in n or "nordvpn" in n:
        brand = "nordvpn"
    elif "surfshark" in n:
        brand = "surfshark"
    elif "express" in n and "vpn" in n:
        brand = "expressvpn"
    else:
        # Fallback to cleaned alphanumeric prefix
        clean_name = re.sub(r'[^a-z0-9]', '', n[:16])
        brand = clean_name or "unknown"

    # Determine duration token
    norm_dur = "std"
    combined = f"{n} {dur_str}"
    if "18m" in combined or "18 month" in combined:
        norm_dur = "18m"
    elif "12m" in combined or "12 month" in combined or "1 year" in combined or "1 yr" in combined:
        norm_dur = "12m"
    elif "24m" in combined or "2 year" in combined or "2 yr" in combined:
        norm_dur = "24m"
    elif "6m" in combined or "6 month" in combined:
        norm_dur = "6m"
    elif "4m" in combined or "4 month" in combined:
        norm_dur = "4m"
    elif "3m" in combined or "3 month" in combined:
        norm_dur = "3m"
    elif "2m" in combined or "2 month" in combined:
        norm_dur = "2m"
    elif "1m" in combined or "1 month" in combined:
        norm_dur = "1m"

    return f"{brand}_{norm_dur}"


def get_product_cluster_key(product: Product) -> str:
    """Helper to extract cluster key directly from a Product model."""
    return extract_canonical_key(product.name, product.duration, product.category)


def get_cluster_display_name(cluster_key: str, products: list[Product]) -> str:
    """Generate a clean, professional master title for a cluster of equivalent products."""
    for p in products:
        if p.name and len(p.name) > 4:
            # Clean off supplier-specific noise tags
            clean = re.sub(r'\(.*?\)', '', p.name)
            clean = re.sub(r'\[.*?\]', '', clean)
            clean = re.sub(r'(Redeem Link|Coupon|Account|Link|FW|NW|3DW|1MW|Dedicated)', '', clean, flags=re.IGNORECASE)
            clean = re.sub(r'\s+', ' ', clean).strip()
            if clean:
                return f"{p.emoji or '📦'} {clean}"
    parts = cluster_key.split("_")
    return " ".join(parts).title()


async def get_clustered_products(db: Database) -> list[dict]:
    """
    Returns all product clusters, highlighting multi-supplier overlaps,
    cheapest priority products, and standby failovers.
    """
    all_prods = await db.get_all_products(enabled_only=False)
    clusters_map: dict[str, list[Product]] = {}

    for p in all_prods:
        ckey = extract_canonical_key(p.name, p.duration, p.category)
        clusters_map.setdefault(ckey, []).append(p)

    res = []
    for ckey, prods in clusters_map.items():
        # Identify distinct suppliers represented in this cluster
        suppliers = set(p.supplier_id for p in prods)
        is_multi_supplier = len(suppliers) > 1

        # Sort products: in-stock first, then lowest supplier_price
        sorted_prods = sorted(
            prods,
            key=lambda x: (
                0 if x.stock > 0 else 1,
                x.supplier_price if x.supplier_price > 0 else 9999.0
            )
        )

        display_title = get_cluster_display_name(ckey, prods)
        cheapest_in_stock = next((p for p in sorted_prods if p.stock > 0), sorted_prods[0] if sorted_prods else None)

        prod_items = []
        for p in sorted_prods:
            is_active_winner = bool(p.enabled)
            diff_from_cheapest = round(p.supplier_price - cheapest_in_stock.supplier_price, 2) if cheapest_in_stock else 0.0

            role = "standby"
            if is_active_winner:
                role = "active_cheapest" if p.id == cheapest_in_stock.id else "active_substitute"
            elif p.stock > 0:
                role = "standby_substitute"
            else:
                role = "out_of_stock"

            prod_items.append({
                "id": p.id,
                "name": p.name,
                "emoji": p.emoji or "📦",
                "supplier_id": p.supplier_id,
                "supplier_name": {
                    "digitalcore": "DigitalCore Store",
                    "prime_digital": "Prime Digital AI",
                    "blaze_ott": "Blaze OTT Shop",
                    "nexvora": "Nexvora Digital Shop",
                }.get(p.supplier_id, p.supplier_id.title()),
                "supplier_product_id": p.supplier_product_id,
                "supplier_price": p.supplier_price,
                "our_price": p.our_price,
                "stock": p.stock,
                "enabled": p.enabled,
                "role": role,
                "price_diff": diff_from_cheapest,
            })

        res.append({
            "cluster_key": ckey,
            "title": display_title,
            "is_multi_supplier": is_multi_supplier,
            "total_variants": len(prods),
            "suppliers": list(suppliers),
            "active_product_id": cheapest_in_stock.id if cheapest_in_stock else None,
            "items": prod_items,
        })

    # Sort so multi-supplier overlapping products appear at the very top!
    res.sort(key=lambda x: (0 if x["is_multi_supplier"] else 1, x["title"]))
    return res


async def run_smart_routing_optimization(db: Database) -> dict:
    """
    Executes automated prioritization and failover across all multi-supplier products:
    1. For each duplicate/equivalent group:
       - Find variants across suppliers.
       - Pick the variant with stock > 0 that has the CHEAPEST supplier_price.
       - Enable that variant (enabled = 1).
       - Put other variants on standby (enabled = 0) so the customer store is clean and never shows duplicate choices!
       - If the cheapest supplier variant was previously active and ran out of stock (stock == 0):
         Automatically activate the substitute supplier variant (even if slightly more expensive) so customer never sees empty stock!
    """
    global RECENT_FAILOVERS

    enabled_setting = await db.get_setting("smart_routing_enabled", "1")
    if enabled_setting == "0":
        return {
            "success": True,
            "status": "disabled",
            "message": "Smart routing nonaktif via pengaturan admin.",
            "actions": [],
        }

    all_prods = await db.get_all_products(enabled_only=False)
    clusters_map: dict[str, list[Product]] = {}

    for p in all_prods:
        ckey = extract_canonical_key(p.name, p.duration, p.category)
        clusters_map.setdefault(ckey, []).append(p)

    actions = []
    now_str = None
    from config.settings import get_wib_now
    now_str = get_wib_now().strftime("%d/%m %H:%M WIB")

    for ckey, prods in clusters_map.items():
        # Only route if there are multiple supplier options for this item
        suppliers = set(p.supplier_id for p in prods)
        if len(suppliers) < 2:
            continue

        # Sort: stock > 0 first, then lowest supplier price
        in_stock_variants = [p for p in prods if p.stock > 0]
        out_of_stock_variants = [p for p in prods if p.stock <= 0]

        in_stock_variants.sort(key=lambda x: x.supplier_price if x.supplier_price > 0 else 9999.0)

        # Winner is the cheapest among in-stock variants, or cheapest overall if all are 0
        winner = in_stock_variants[0] if in_stock_variants else sorted(prods, key=lambda x: x.supplier_price)[0]

        # Check if this represents a failover substitution
        # e.g., if another variant was cheaper but has 0 stock
        cheapest_overall = min(prods, key=lambda x: x.supplier_price if x.supplier_price > 0 else 9999.0)
        is_failover_substitute = (winner.id != cheapest_overall.id and cheapest_overall.stock <= 0 and winner.stock > 0)

        # Update winner to enabled = True
        if not winner.enabled:
            await db.update_product_status(winner.id, True)
            winner.enabled = True
            reason_text = (
                f"Stok {cheapest_overall.supplier_id} habis (0), beralih ke {winner.supplier_id} (${winner.supplier_price:.2f}) sebagai cadangan"
                if is_failover_substitute else
                f"Diaktifkan sebagai opsi termurah (${winner.supplier_price:.2f})"
            )
            act = {
                "type": "failover" if is_failover_substitute else "cheapest_activated",
                "cluster": ckey,
                "product_name": winner.name,
                "winner_supplier": winner.supplier_id,
                "new_supplier": winner.supplier_id,
                "winner_price": winner.supplier_price,
                "cheapest_supplier": cheapest_overall.supplier_id,
                "cheapest_price": cheapest_overall.supplier_price,
                "time": now_str,
                "timestamp": now_str,
                "reason": reason_text,
                "note": reason_text,
            }
            actions.append(act)
            RECENT_FAILOVERS.insert(0, act)
            RECENT_FAILOVERS = RECENT_FAILOVERS[:30]

        # Disable all other variants in this cluster so catalog doesn't show duplicates
        for other in prods:
            if other.id != winner.id and other.enabled:
                await db.update_product_status(other.id, False)
                other.enabled = False

    logger.info(f"Smart routing optimization finished: {len(actions)} auto-switch/failover actions taken.")
    return {
        "success": True,
        "status": "active",
        "actions_taken": len(actions),
        "actions": actions,
        "recent_failovers": RECENT_FAILOVERS[:10],
    }

