"""
Smart Multi-Supplier Router & Dynamic Failover System.
Automatically clusters equivalent products across all suppliers (DigitalCore, Prime Digital,
Blaze OTT, Nexvora, Nanolaroma) as well as same-supplier duplicates, prioritizes the lowest supplier cost
(cheapest modal/HPP), and automatically activates a substitute if the active supplier runs out of stock.
"""
import re
import json
import logging
from typing import Optional
from core.database import Database
from core.models import Product

logger = logging.getLogger("dropship.smart_router")

# Global in-memory log of recent failover actions
RECENT_FAILOVERS: list[dict] = []


def _extract_duration_token(clean_name: str, duration: str) -> str:
    """Extract normalized duration token using word boundaries so '24 month' never matches '4m'."""
    combined = f"{clean_name} {(duration or '').lower().strip()}"
    # Strip token/credit/capacity/invite numbers so '50M Token' never becomes '50 months'
    dur_clean = re.sub(r"\b\d+\s*(?:k|m|b|billion)?\s*(?:tokens?|credits?|crd|cr)\b", " ", combined)
    dur_clean = re.sub(r"\b\d+\s*(?:credits?|crd|cr|gb|invitations?|invite|users?)\b", " ", dur_clean)

    m_yr = re.search(r"\b(\d+)\s*(?:years?|tahun|thn|năm|nam|yrs?|yr|y)\b", dur_clean)
    if m_yr:
        return f"{int(m_yr.group(1)) * 12}m"

    m_mo = re.search(r"\b(\d+)\s*(?:months?|bulan|bln|tháng|thang|mos?|m)\b", dur_clean)
    if m_mo:
        return f"{int(m_mo.group(1))}m"

    m_da = re.search(r"\b(\d+)\s*(?:days?|hari|ngày|ngay|d)\b", dur_clean)
    if m_da:
        return f"{int(m_da.group(1))}d"

    return "std"


def _extract_tier_parts(clean_name: str, brand: str) -> list[str]:
    """Extract capacity, token, dollar, or credit tier qualifiers so distinct SKU tiers stay separate."""
    tiers: list[str] = []
    for a, b in re.findall(r"\b(\d+(?:\.\d+)?)\s*\$|\$\s*(\d+(?:\.\d+)?)\b", clean_name):
        tiers.append(f"${a or b}")

    norm_tok_str = re.sub(r"\b1\s*billion\b", "1b", clean_name)
    for a, b in re.findall(
        r"\b(\d+\s*(?:k|m|b))\s*(?:tokens?|credits?|crd|cr)\b|\b(\d+)\s*(?:credits?|crd|cr)\b",
        norm_tok_str,
    ):
        tiers.append((a or b).replace(" ", ""))

    for g in re.findall(r"\b(\d+)\s*gb\b", clean_name):
        tiers.append(f"{g}gb")

    for iv in re.findall(r"\b(\d+)\s*(?:invitations?|invite|users?)\b", clean_name):
        tiers.append(f"{iv}inv")

    # Generic 'Muse AI' title represents the 1B token SKU unless 31B is specified
    if brand == "muse_ai" and not tiers:
        tiers.append("1b")

    return tiers


_BRAND_RULES: list[tuple[tuple[str, ...], str]] = [
    (("test api", "api test"), "test_api"),
    (("chatgpt", "chat gpt"), "chatgpt"),
    (("codex",), "codex_api"),
    (("claude",), "claude"),
    (("elevenreader",), "elevenreader"),
    (("elevenlabs", "eleven labs", "elenvenlabs"), "elevenlabs"),
    (("lovable",), "lovable"),
    (("perplexity",), "perplexity"),
    (("deepseek", "kimi"), "kimi_deepseek"),
    (("midjourney",), "midjourney"),
    (("muse",), "muse_ai"),
    (("magic patterns",), "magic_patterns"),
    (("grammarly",), "grammarly"),
    (("elsa",), "elsa_speak"),
    (("meitu",), "meitu"),
    (("copilot",), "copilot"),
    (("prime video",), "prime_video"),
    (("amazon music",), "amazon_music"),
    (("amazon prime",), "amazon_prime"),
    (("apple music",), "apple_music"),
    (("apple tv",), "apple_tv"),
    (("youtube",), "youtube"),
    (("netflix",), "netflix"),
    (("spotify",), "spotify"),
    (("disney",), "disney"),
    (("crunchyroll",), "crunchyroll"),
    (("pocket fm",), "pocket_fm"),
    (("tidal",), "tidal"),
    (("shahid",), "shahid_vip"),
    (("duolingo",), "duolingo"),
    (("coursera",), "coursera"),
    (("edx",), "edx"),
    (("scribd",), "scribd"),
    (("capcut",), "capcut"),
    (("figma",), "figma"),
    (("picsart",), "picsart"),
    (("framer",), "framer"),
    (("miro",), "miro"),
    (("linear",), "linear"),
    (("replit",), "replit"),
    (("render",), "render"),
    (("jetbrains",), "jetbrains"),
    (("ilovepdf",), "ilovepdf"),
    (("zoom",), "zoom"),
    (("outlook", "hotmail"), "outlook_mails"),
    (("edu email",), "edu_email"),
    (("linkedin",), "linkedin"),
    (("nordvpn",), "nordvpn"),
    (("surfshark",), "surfshark"),
    (("expressvpn",), "expressvpn"),
    (("avira",), "avira_vpn"),
    (("hma",), "hma_vpn"),
    (("v2ray", "trojan"), "v2ray"),
]


def extract_canonical_key(name: str, duration: str = "", category: str = "") -> str:
    """
    Extract a canonical product grouping key from product name, duration, and category.
    Clusters equivalent SKUs across suppliers (and within the same supplier) while separating
    distinct plans, credit packs, admin panels, and bundles accurately.
    """
    raw_clean = re.sub(r"<[^>]+>", " ", name or "").lower().strip()
    n = re.sub(r"\bnord\s*vpn\b", "nordvpn", raw_clean)
    n = re.sub(r"\bexpress\s*vpn\b", "expressvpn", n)
    n = re.sub(r"\bduo\s*lingo\b", "duolingo", n)
    n = re.sub(r"\bcap\s*cut\b", "capcut", n)
    n = re.sub(r"\bms\s*365\b|\bmicros(?:oft|otf)\s*(?:office\s*)?365\b|\boffice\s*365\b", "ms365", n)

    brand = ""
    if "chatgpt" in n:
        if "free offer" in n:
            if "googlemail" in n and "oaic" in n:
                brand = "chatgpt_free_googlemail_oaic"
            elif "googlemail" in n and "cslive" in n:
                brand = "chatgpt_free_googlemail_cslive"
            elif "gmail" in n and "oaic" in n:
                brand = "chatgpt_free_gmail_oaic"
            elif "gmail" in n and "cslive" in n:
                brand = "chatgpt_free_gmail_cslive"
            else:
                brand = "chatgpt_free_offer"
        elif "business offer" in n:
            brand = "chatgpt_biz_offer_googlemail" if "googlemail" in n else "chatgpt_biz_offer_gmail"
        elif "business" in n:
            brand = "chatgpt_business"
        else:
            brand = "chatgpt"
    elif "gemini" in n:
        if "youtube" in n or "yt" in n:
            brand = "gemini_yt"
        elif "plus" in n:
            brand = "gemini_plus"
        elif "pro" in n:
            brand = "gemini_pro"
        else:
            brand = "gemini"
    elif "notion" in n:
        brand = "notion_business" if "business" in n else ("notion_plus" if "plus" in n else "notion")
    elif "canva" in n:
        if "admin" in n or "panel" in n:
            brand = "canva_admin"
        elif "edu" in n:
            brand = "canva_edu"
        else:
            brand = "canva"
    elif "gpt" in n and "po" in n and "chatgpt" not in n:
        brand = "gpt_plus_po"
    elif "adobe" in n:
        brand = "adobe_express" if "express" in n else "adobe"
    elif "autodesk" in n:
        brand = "autodesk_panel" if ("admin" in n or "panel" in n) else "autodesk"
    elif "ms365" in n:
        brand = "ms365_admin" if ("admin" in n or "family" in n) else "ms365_personal"
    elif "lovable" in n and "edu" in n:
        brand = "lovable_edu"
    elif "gmail" in n:
        if "usa" in n:
            brand = "gmail_usa"
        elif "old" in n:
            brand = "gmail_old"
        else:
            brand = "gmail_std"
    elif "telegram" in n:
        if "unfreeze" in n:
            brand = "telegram_unfreeze"
        elif "usa" in n:
            brand = "telegram_usa"
        elif "group" in n:
            brand = "telegram_groups"
        else:
            brand = "telegram_premium"
    else:
        for keywords, mapped in _BRAND_RULES:
            if any(kw in n for kw in keywords):
                brand = mapped
                break

    if not brand:
        brand = re.sub(r"[^a-z0-9]", "", n[:18]) or "unknown"

    norm_dur = _extract_duration_token(n, duration)
    tiers = _extract_tier_parts(n, brand)
    tier_suffix = "_" + "_".join(tiers) if tiers else ""
    return f"{brand}{tier_suffix}_{norm_dur}"


def get_product_cluster_key(product: Product) -> str:
    """Helper to extract cluster key directly from a Product model."""
    return extract_canonical_key(product.name, product.duration, product.category)


def get_cluster_display_name(cluster_key: str, products: list[Product]) -> str:
    """Generate a clean, professional master title for a cluster of equivalent products."""
    for p in products:
        if p.name and len(p.name) > 4:
            clean = re.sub(r"<[^>]+>", "", p.name)
            clean = re.sub(r"\(.*?\)", "", clean)
            clean = re.sub(r"\[.*?\]", "", clean)
            clean = re.sub(r"(Redeem Link|Coupon|Account|Link|FW|NW|3DW|1MW|Dedicated)", "", clean, flags=re.IGNORECASE)
            clean = re.sub(r"\s+", " ", clean).strip()
            if clean:
                return f"{p.emoji or '📦'} {clean}"
    parts = cluster_key.split("_")
    return " ".join(parts).title()


async def get_clustered_products(db: Database) -> list[dict]:
    """
    Returns all product clusters, highlighting multi-supplier & duplicate overlaps,
    cheapest priority products, and standby failovers.
    """
    all_prods = await db.get_all_products(enabled_only=False)
    clusters_map: dict[str, list[Product]] = {}

    for p in all_prods:
        ckey = extract_canonical_key(p.name, p.duration, p.category)
        clusters_map.setdefault(ckey, []).append(p)

    res = []
    for ckey, prods in clusters_map.items():
        suppliers = set(p.supplier_id for p in prods)
        is_multi_supplier = len(suppliers) > 1
        is_duplicate_group = len(prods) > 1

        # Sort products: in-stock first, then lowest supplier_price
        sorted_prods = sorted(
            prods,
            key=lambda x: (
                0 if x.stock > 0 else 1,
                x.supplier_price if x.supplier_price > 0 else 9999.0,
            ),
        )

        display_title = get_cluster_display_name(ckey, prods)
        cheapest_in_stock = next((p for p in sorted_prods if p.stock > 0), sorted_prods[0] if sorted_prods else None)

        prod_items = []
        for p in sorted_prods:
            is_active_winner = bool(p.enabled)
            diff_from_cheapest = round(p.supplier_price - cheapest_in_stock.supplier_price, 2) if cheapest_in_stock else 0.0

            role = "standby"
            if is_active_winner:
                role = "active_cheapest" if cheapest_in_stock and p.id == cheapest_in_stock.id else "active_substitute"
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
                    "nanolaroma": "Nanolaroma Store",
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
            "is_duplicate_group": is_duplicate_group,
            "total_variants": len(prods),
            "suppliers": list(suppliers),
            "active_product_id": cheapest_in_stock.id if cheapest_in_stock else None,
            "items": prod_items,
        })

    # Prioritize multi-supplier & duplicate overlapping clusters at the top
    res.sort(key=lambda x: (0 if x["is_multi_supplier"] else (1 if x["is_duplicate_group"] else 2), x["title"]))
    return res


async def run_smart_routing_optimization(db: Database) -> dict:
    """
    Executes automated deduplication, cheapest prioritization, and failover across all 4 suppliers
    (as well as duplicate variants within the same supplier):
    1. Group equivalent SKUs via extract_canonical_key.
    2. Exclude internal test SKUs and explicitly manual-disabled SKUs.
    3. Pick the single in-stock variant with CHEAPEST supplier_price (or cheapest overall if all are 0).
    4. Enable ONLY the winner (enabled = 1) and mark all duplicates standby (enabled = 0, reason='smart_router').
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
    always_ids = await db.get_always_enabled_ids()
    fixed_top_ids = await db.get_fixed_top_pin_ids()
    fixed_top_set = set(fixed_top_ids)
    pins_raw = await db.get_setting("catalog_custom_pins", "[]")
    try:
        pins = [int(x) for x in json.loads(pins_raw)] if pins_raw else []
    except Exception:
        pins = []
    pins_dirty = False
    fixed_dirty = False
    clusters_map: dict[str, list[Product]] = {}

    for p in all_prods:
        ckey = extract_canonical_key(p.name, p.duration, p.category)
        clusters_map.setdefault(ckey, []).append(p)

    actions = []
    from config.settings import get_wib_now
    now_str = get_wib_now().strftime("%d/%m %H:%M WIB")

    for ckey, prods in clusters_map.items():
        if ckey.startswith("test_api"):
            continue

        eligible_prods = [
            p for p in prods
            if getattr(p, "auto_disabled_reason", "") != "manual"
            and "test api" not in (p.name or "").lower()
            and "api test" not in (p.name or "").lower()
        ]
        if len(eligible_prods) == 1:
            solo = eligible_prods[0]
            if (not solo.enabled) and (
                getattr(solo, "auto_disabled_reason", "") == "smart_router"
                or solo.id in always_ids
            ):
                await db.update_product_status(solo.id, True, reason="")
                solo.enabled = True
            continue
        if len(eligible_prods) < 2:
            continue

        in_stock_variants = [p for p in eligible_prods if p.stock > 0]
        in_stock_variants.sort(key=lambda x: (x.supplier_price if x.supplier_price > 0 else 9999.0, x.our_price))
        always_variants = sorted(
            [p for p in eligible_prods if p.id in always_ids],
            key=lambda x: (0 if x.id in fixed_top_set else 1, x.id),
        )

        cheapest_overall = min(
            eligible_prods,
            key=lambda x: (x.supplier_price if x.supplier_price > 0 else 9999.0, x.our_price),
        )
        if in_stock_variants:
            winner = in_stock_variants[0]
        elif always_variants:
            # Keep admin-designated always-on / Page 1-2 product active even when all variants hit stock=0
            winner = always_variants[0]
        else:
            winner = cheapest_overall
        is_failover_substitute = (winner.id != cheapest_overall.id and cheapest_overall.stock <= 0 and winner.stock > 0)

        # Ensure winner is enabled
        if not winner.enabled:
            await db.update_product_status(winner.id, True, reason="")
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

        # Preserve Page 1-2 slot lock during supplier failover by swapping winner into top_variant's exact slot
        if winner.id not in fixed_top_set:
            top_variant = next((p for p in eligible_prods if p.id in fixed_top_set), None)
            if top_variant:
                if top_variant.id in pins:
                    t_idx = pins.index(top_variant.id)
                    if winner.id in pins:
                        w_idx = pins.index(winner.id)
                        pins[t_idx], pins[w_idx] = winner.id, top_variant.id
                    else:
                        pins[t_idx] = winner.id
                        pins.append(top_variant.id)
                    pins_dirty = True
                if top_variant.id in fixed_top_ids:
                    ft_idx = fixed_top_ids.index(top_variant.id)
                    fixed_top_ids[ft_idx] = winner.id
                    fixed_top_set.discard(top_variant.id)
                    fixed_top_set.add(winner.id)
                    fixed_dirty = True

        # Disable all duplicate variants in this cluster so catalog stays clean
        for other in eligible_prods:
            if other.id != winner.id and (other.enabled or getattr(other, "auto_disabled_reason", "") != "smart_router"):
                await db.update_product_status(other.id, False, reason="smart_router")
                other.enabled = False
                other.auto_disabled_reason = "smart_router"

    if pins_dirty and pins:
        await db.set_setting("catalog_custom_pins", json.dumps(pins))
        db.clear_products_cache()
    if fixed_dirty and fixed_top_ids:
        await db.set_fixed_top_pin_ids(fixed_top_ids)

    logger.info(f"Smart routing optimization finished: {len(actions)} auto-switch/failover actions taken.")
    return {
        "success": True,
        "status": "active",
        "actions_taken": len(actions),
        "actions": actions,
        "recent_failovers": RECENT_FAILOVERS[:10],
    }
