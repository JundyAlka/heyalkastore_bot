"""
Product utility functions: description handling, supplier resetting, and validation.
"""
import logging
from typing import Optional, Tuple
from core.database import Database
from core.models import Product

logger = logging.getLogger("dropship.product_utils")


async def get_supplier_product_description(
    db: Database,
    product: Product,
    dc_client=None,
    prime_client=None,
) -> str:
    """
    Retrieve the authentic supplier description for a product.
    1. Returns product.supplier_description if available in DB.
    2. Otherwise queries supplier API (DigitalCore or Prime Digital) and caches it in DB.
    """
    # 1. Check if product already has authentic supplier_description in DB
    if product.supplier_description and product.supplier_description.strip() not in ("", "⚡", "⚡️"):
        return product.supplier_description.strip()

    if product.supplier_id == "prime_digital":
        # 2. Try Prime Digital API
        if prime_client:
            try:
                p_data = await prime_client.get_product(product.supplier_product_id)
                if p_data and p_data.get("description"):
                    raw = p_data["description"].strip()
                    if raw and raw not in ("⚡", "⚡️"):
                        try:
                            await db.db.execute(
                                "UPDATE products SET supplier_description=? WHERE id=?",
                                (raw, product.id)
                            )
                            await db.db.commit()
                            product.supplier_description = raw
                        except Exception as e:
                            logger.warning(f"Could not cache supplier_description: {e}")
                        return raw
            except Exception as e:
                logger.debug(f"Prime get_product failed: {e}")

        fallback = f"• Layanan resmi {product.name} ({product.duration or 'Original'})\n• Data kredensial / akses dikirim otomatis instan"
        return fallback

    elif product.supplier_id == "digitalcore":
        # 1. Try DC client API
        if dc_client:
            try:
                p_data = await dc_client.get_product(product.supplier_product_id)
                if p_data and p_data.get("description") and p_data.get("description").strip() not in ("", "⚡", "⚡️"):
                    raw = p_data["description"].strip()
                    try:
                        await db.db.execute(
                            "UPDATE products SET supplier_description=? WHERE id=?",
                            (raw, product.id)
                        )
                        await db.db.commit()
                        product.supplier_description = raw
                    except Exception as e:
                        logger.warning(f"Could not cache supplier_description: {e}")
                    return raw
            except Exception as e:
                logger.debug(f"DC get_product failed: {e}")

        # 2. Check PRODUCT_METADATA / terms
        from core.digitalcore_client import PRODUCT_METADATA, FALLBACK_PRODUCTS
        meta = PRODUCT_METADATA.get(product.supplier_product_id)
        if meta and meta.get("terms"):
            clean_terms = [t for t in meta["terms"] if "garansi" not in t.lower() and "warranty" not in t.lower()]
            if clean_terms:
                raw = "\n".join(clean_terms).strip()
                try:
                    await db.db.execute(
                        "UPDATE products SET supplier_description=? WHERE id=?",
                        (raw, product.id)
                    )
                    await db.db.commit()
                    product.supplier_description = raw
                except Exception:
                    pass
                return raw

        # 3. Check FALLBACK_PRODUCTS
        for fb in FALLBACK_PRODUCTS:
            if fb.get("id") == product.supplier_product_id:
                desc = (fb.get("description") or "").strip()
                if desc and desc not in ("⚡", "⚡️"):
                    try:
                        await db.db.execute(
                            "UPDATE products SET supplier_description=? WHERE id=?",
                            (desc, product.id)
                        )
                        await db.db.commit()
                        product.supplier_description = desc
                    except Exception:
                        pass
                    return desc
                break

        fallback = f"• Layanan resmi {product.name} ({product.duration or 'Original'})\n• Data kredensial / akses dikirim otomatis instan"
        return fallback

    return f"• Layanan resmi {product.name} ({product.duration or 'Original'})\n• Data kredensial / akses dikirim otomatis instan"


async def reset_product_to_supplier_description(
    db: Database,
    product_id: int,
    dc_client=None,
    prime_client=None,
) -> Tuple[bool, str]:
    """
    Reset a product's description in the database to the supplier's authentic description.
    """
    p = await db.get_product(product_id)
    if not p:
        return False, "Produk tidak ditemukan"

    new_desc = await get_supplier_product_description(db, p, dc_client, prime_client)
    await db.update_product_description(p.id, new_desc)
    try:
        await db.db.execute("UPDATE products SET supplier_description=? WHERE id=?", (new_desc, p.id))
        await db.db.commit()
    except Exception:
        pass
    p.description = new_desc
    p.supplier_description = new_desc
    return True, new_desc


async def reset_all_products_to_supplier_descriptions(
    db: Database,
    dc_client=None,
    prime_client=None,
) -> Tuple[int, int]:
    """
    Reset all products in database to their authentic supplier descriptions.
    Returns (updated_count, total_count).
    """
    products = await db.get_all_products(enabled_only=False)
    updated = 0
    for p in products:
        try:
            ok, _ = await reset_product_to_supplier_description(db, p.id, dc_client, prime_client)
            if ok:
                updated += 1
        except Exception as e:
            logger.warning(f"Failed to reset product #{p.id} ({p.name}): {e}")
    return updated, len(products)
