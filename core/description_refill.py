"""
Smart Description Auto-Refill & Paraphrase Analyzer.

Detects active catalog products with missing or generic placeholder descriptions
(e.g. "Instant automated digital delivery." or empty), borrows rich descriptions
from matching/sibling products in the database (including disabled/out-of-stock
entries from other suppliers) or curated knowledge templates, lightly paraphrases
the wording while preserving core specs, updates the catalog immediately, and
notifies Bot Utama (stock_bot) so the admin can review or revise if needed.
"""
import html
import logging
import re
from typing import Optional

from aiogram import Bot
from aiogram.enums import ParseMode
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from core.database import Database
from core.models import Product
from core.smart_router import extract_canonical_key

logger = logging.getLogger("dropship.desc_refill")

_GENERIC_EXACT = {
    "",
    "⚡",
    "⚡️",
    "-",
    "none",
    "instant automated digital delivery",
    "instant automated digital delivery.",
    "automated digital delivery",
    "digital delivery",
}

_STOP_TOKENS = {
    "pro", "plus", "premium", "plan", "account", "akun", "promo", "full",
    "warranty", "warentry", "garansi", "private", "shared", "link", "redeem",
    "month", "months", "bulan", "year", "years", "tahun", "1m", "2m", "3m",
    "6m", "12m", "1y", "2y", "fw", "nw", "po", "ind", "global", "no", "card",
}

_PHRASE_PARAPHRASE_MAP = [
    (r"\bInstant automated digital delivery\.?", "Pengiriman cepat & otomatis setelah order terverifikasi"),
    (r"\bFull [Ww]arranty\b|\bfull warentry\b", "Garansi penuh selama masa aktif"),
    (r"\bPrivate [Aa]ccount\b", "Akun privat khusus satu pengguna"),
    (r"\bShared [Aa]ccount\b", "Akun sharing siap pakai"),
    (r"\bNo VPN [Rr]equired\b", "Bebas akses tanpa perlu VPN"),
    (r"\bMulti[- ]?device support(?:ed)?\b", "Bisa digunakan di berbagai perangkat"),
    (r"\bOfficial [Tt]eam [Ii]nvite\b", "Akses resmi via undangan tim"),
    (r"\bReplace if issue\b|\bReplacement warranty\b", "Garansi ganti baru jika ada kendala"),
    (r"\bvia\s+(?:nanolaroma|nexvora|blaze(?:\s+ott)?|prime(?:\s+digital(?:\s+ai)?)?|digitalcore)(?:\s+digital|\s+shop|\s+store)?(?:\s+api)?\b", ""),
    (r"@[A-Za-z0-9_]+", ""),
    (r"https?://\S+", ""),
]

_CURATED_FALLBACKS: list[tuple[tuple[str, ...], str]] = [
    (
        ("duolingo",),
        "🦉 Akses penuh Duolingo Super bebas iklan & belajar tanpa batas.\n"
        "❤️ Heart (nyawa) unlimited untuk latihan & kuis harian.\n"
        "📌 Ketentuan & masa aktif sesuai varian paket yang dipilih.",
    ),
    (
        ("gemini",),
        "✨ Akses Google Gemini Pro dengan kapasitas AI canggih & prioritas respon.\n"
        "📂 Dukungan integrasi dokumen, gambar, dan produktivitas Google.\n"
        "📌 Masa aktif & ketentuan login sesuai deskripsi varian.",
    ),
    (
        ("chatgpt", "chat gpt", "gpt plus", "gpt pro", "openai"),
        "🤖 Akses penuh ChatGPT Plus / GPT terbaru dengan respon cepat & prioritas.\n"
        "🧠 Mendukung analisis file, gambar, coding, serta browsing real-time.\n"
        "📌 Masa aktif & panduan akses sesuai varian paket.",
    ),
    (
        ("claude",),
        "⚡ Akses Claude AI Pro untuk penulisan, riset, dan coding tingkat lanjut.\n"
        "📄 Mendukung konteks panjang serta pemrosesan dokumen & kode.\n"
        "📌 Ketentuan penggunaan & durasi sesuai paket yang dipilih.",
    ),
    (
        ("spotify",),
        "🎵 Streaming musik Spotify Premium bebas iklan dengan audio jernih.\n"
        "📥 Bisa download lagu untuk didengarkan secara offline.\n"
        "📌 Masa aktif & ketentuan aktivasi sesuai deskripsi paket.",
    ),
    (
        ("canva",),
        "🎨 Akses penuh Canva Pro: jutaan template, foto, elemen & font premium.\n"
        "✂️ Fitur Background Remover, Magic Resize & ekspor HD tanpa watermark.\n"
        "📌 Durasi aktif sesuai varian paket yang dipilih.",
    ),
    (
        ("capcut",),
        "🎬 Editing video CapCut Pro dengan semua efek, filter & transisi terbuka.\n"
        "✨ Ekspor kualitas hingga 4K tanpa watermark & fitur AI Auto-Caption.\n"
        "📌 Masa aktif & ketentuan akses sesuai paket.",
    ),
    (
        ("netflix",),
        "🍿 Nonton film & serial Netflix kualitas HD/4K bebas iklan.\n"
        "📱 Bisa diakses di HP, tablet, laptop, maupun Smart TV.\n"
        "📌 Durasi & aturan pemakaian sesuai deskripsi varian.",
    ),
    (
        ("youtube",),
        "▶️ YouTube Premium bebas iklan di semua video + fitur putar latar belakang.\n"
        "🎶 Sudah termasuk akses penuh YouTube Music Premium & download offline.\n"
        "📌 Masa aktif & ketentuan aktivasi sesuai paket.",
    ),
    (
        ("notion",),
        "📓 Upgrade Notion Plus / Business untuk catatan, database, dan kolaborasi tim.\n"
        "☁️ Upload file tanpa batas & histori versi halaman lebih panjang.\n"
        "📌 Ketentuan & masa aktif sesuai varian paket yang dipilih.",
    ),
    (
        ("lovable",),
        "💜 Akses Lovable AI untuk membangun aplikasi web full-stack secara instan.\n"
        "🚀 Mendukung generasi UI, logika backend & deployment cepat.\n"
        "📌 Durasi & limit kredit sesuai paket yang dipilih.",
    ),
    (
        ("cursor",),
        "💻 Akses Cursor Pro AI Code Editor dengan model coding premium.\n"
        "⚡ Fitur autocomplete cerdas, chat codebase & multi-file edit.\n"
        "📌 Ketentuan & durasi akses sesuai paket berlangganan.",
    ),
    (
        ("elevenlabs",),
        "🎙️ Akses ElevenLabs AI Voice Generator dengan kualitas suara natural.\n"
        "🔊 Mendukung text-to-speech multi-bahasa & voice cloning.\n"
        "📌 Kuota karakter & masa aktif sesuai varian paket.",
    ),
    (
        ("nordvpn", "surfshark", "expressvpn", "vpn"),
        "🔐 Koneksi VPN cepat & terenkripsi untuk privasi internet maksimal.\n"
        "🌍 Akses server global multi-negara tanpa batasan bandwidth.\n"
        "📌 Masa aktif & jumlah perangkat sesuai varian paket.",
    ),
]


def is_description_missing_or_generic(desc: Optional[str], prod_name: str = "") -> bool:
    """Return True if a product's description is empty, generic boilerplate, or just repeats its name."""
    raw = (desc or "").strip()
    if not raw:
        return True
    low = raw.lower().strip()
    if low in _GENERIC_EXACT:
        return True
    # Strip boilerplate line and check what remains
    cleaned_lines = [
        ln.strip() for ln in raw.splitlines()
        if ln.strip()
        and "instant automated digital delivery" not in ln.lower()
        and "garansi selama masa aktif" not in ln.lower()
        and "layanan support 24/7" not in ln.lower()
    ]
    if not cleaned_lines:
        return True
    joined = " ".join(cleaned_lines).strip()
    alnum = re.sub(r"[^\w\d]", "", joined)
    if len(alnum) < 15:
        return True
    if prod_name:
        norm_desc = re.sub(r"[^\w\d]", "", joined.lower())
        norm_name = re.sub(r"[^\w\d]", "", prod_name.lower())
        if norm_desc == norm_name or (len(norm_desc) <= len(norm_name) + 6 and norm_name in norm_desc):
            return True
    return False


def _tokenize_name(name: str) -> set[str]:
    tokens = set(re.findall(r"[a-z0-9]+", (name or "").lower()))
    return {t for t in tokens if len(t) >= 2 and t not in _STOP_TOKENS}


def _paraphrase_and_polish_description(raw_desc: str, prod: Product) -> str:
    """
    Lightly paraphrase and clean a borrowed description so core specs remain intact
    while phrasing reads fresh, natural Indonesian without leaked supplier tags.
    """
    lines = []
    seen = set()
    for ln in (raw_desc or "").splitlines():
        s = ln.strip()
        if not s:
            continue
        if "instant automated digital delivery" in s.lower():
            continue
        for pattern, repl in _PHRASE_PARAPHRASE_MAP:
            s = re.sub(pattern, repl, s, flags=re.IGNORECASE).strip()
        s = re.sub(r"\s{2,}", " ", s).strip(" -•–—")
        if not s or len(re.sub(r"[^\w\d]", "", s)) < 4:
            continue
        key = s.lower()
        if key in seen:
            continue
        seen.add(key)
        lines.append(s)

    if not lines:
        return ""
    dur = (prod.duration or "").strip()
    if dur and not any(dur.lower() in l.lower() for l in lines):
        lines.append(f"⏱️ Masa aktif paket: {dur} (bergantung varian yang dipilih).")
    return "\n".join(lines[:6])


def _find_best_sibling_description(target: Product, all_prods: list[Product]) -> tuple[Optional[Product], str]:
    """
    Search ALL products in DB (including disabled / stock=0 / other suppliers)
    for a matching product that already has a rich description.
    """
    target_ckey = extract_canonical_key(target.name or "", target.duration or "")
    target_tokens = _tokenize_name(target.name or "")

    best_prod: Optional[Product] = None
    best_score = 0

    for cand in all_prods:
        if cand.id == target.id:
            continue
        if is_description_missing_or_generic(cand.description, cand.name):
            continue

        cand_ckey = extract_canonical_key(cand.name or "", cand.duration or "")
        score = 0
        if target_ckey and cand_ckey and target_ckey == cand_ckey:
            score += 100
        cand_tokens = _tokenize_name(cand.name or "")
        overlap = target_tokens & cand_tokens
        if overlap:
            score += len(overlap) * 25
            # Bonus if brand/first meaningful token matches
            if any(len(t) >= 4 for t in overlap):
                score += 20
        if target.category and cand.category and target.category.lower() == cand.category.lower():
            score += 10

        if score > best_score:
            best_score = score
            best_prod = cand

    if best_prod and best_score >= 45:
        polished = _paraphrase_and_polish_description(best_prod.description, target)
        if not is_description_missing_or_generic(polished, target.name):
            return best_prod, polished

    # Fallback to curated brand knowledge base
    low_name = (target.name or "").lower()
    for keywords, template_desc in _CURATED_FALLBACKS:
        if any(kw in low_name for kw in keywords):
            dur = (target.duration or "").strip()
            desc = template_desc
            if dur and dur.lower() not in desc.lower():
                desc += f"\n⏱️ Durasi aktif: {dur}."
            return None, desc

    return None, ""


async def regenerate_product_description_from_siblings(db: Database, product_id: int) -> dict:
    """
    On-demand regeneration of a single product's description using matching sibling
    products in the database (including disabled/off-stock items) or curated templates.
    Updates DB immediately and returns result metadata for Bot Utama preview.
    """
    prod = await db.get_product(product_id)
    if not prod:
        return {"success": False, "error": "Produk tidak ditemukan."}

    all_prods = await db.get_all_products(enabled_only=False)
    sibling, new_desc = _find_best_sibling_description(prod, all_prods)
    if not new_desc:
        return {
            "success": False,
            "error": "Belum ditemukan produk sejenis dengan deskripsi lengkap di katalog/database.",
        }

    await db.update_product_description(prod.id, new_desc)
    db.clear_products_cache()
    source_label = (
        f"Produk Sejenis: '{sibling.name[:36]}' (#{sibling.id})"
        if sibling
        else "Smart Analyzer Template"
    )
    logger.info(f"On-demand description regenerate for #{prod.id} ({prod.name}) from {source_label}")
    return {
        "success": True,
        "product": prod,
        "source": source_label,
        "new_desc": new_desc,
    }


async def auto_refill_missing_descriptions(
    db: Database,
    stock_bot: Optional[Bot] = None,
    admin_user_id: int = 0,
) -> list[dict]:
    """
    Scan enabled products for missing/generic descriptions, refill them automatically
    from matching sibling products (including off-stock/disabled entries) or curated
    knowledge, update the DB immediately, and notify Bot Utama for admin review.
    """
    all_prods = await db.get_all_products(enabled_only=False)
    enabled_prods = [p for p in all_prods if p.enabled]
    updated_items: list[dict] = []

    for prod in enabled_prods:
        if not is_description_missing_or_generic(prod.description, prod.name):
            continue

        sibling, new_desc = _find_best_sibling_description(prod, all_prods)
        if not new_desc:
            continue

        await db.update_product_description(prod.id, new_desc)
        source_label = (
            f"Referensi '{sibling.name[:32]}' (#{sibling.id})"
            if sibling
            else "Smart Analyzer Template"
        )
        updated_items.append({
            "id": prod.id,
            "name": prod.display_name(),
            "source": source_label,
            "new_desc": new_desc,
        })

    if updated_items:
        db.clear_products_cache()
        logger.info(
            f"Description Auto-Refill: updated {len(updated_items)} product(s) "
            f"({[x['id'] for x in updated_items]})."
        )
        if stock_bot and admin_user_id:
            try:
                lines = [
                    "📝 <b>AUTO-REFILL DESKRIPSI PRODUK SELESAI</b>",
                    "━━━━━━━━━━━━━━━━━━━━",
                    f"Sistem mendeteksi <b>{len(updated_items)} produk</b> tanpa deskripsi dan otomatis melengkapinya dari produk sejenis yang cocok:\n",
                ]
                buttons = []
                for item in updated_items[:8]:
                    snippet = item["new_desc"].replace("\n", " • ")[:95]
                    lines.append(
                        f"• <b>{html.escape(item['name'])}</b> (<code>#{item['id']}</code>)\n"
                        f"  <i>Sumber: {html.escape(item['source'])}</i>\n"
                        f"  <code>{html.escape(snippet)}...</code>"
                    )
                    buttons.append([
                        InlineKeyboardButton(
                            text=f"✏️ Revisi #{item['id']} ({item['name'][:22]})",
                            callback_data=f"adj:desc_prompt:{item['id']}",
                        )
                    ])
                if len(updated_items) > 8:
                    lines.append(f"\n<i>...dan {len(updated_items) - 8} produk lainnya sudah diperbarui di katalog.</i>")
                lines.append("\n💡 <i>Sudah langsung aktif di katalog Bot Store. Klik tombol di bawah jika ingin merevisi salah satu:</i>")
                buttons.append([InlineKeyboardButton(text="📦 Kelola Semua Produk", callback_data="adm:products_screen")])

                await stock_bot.send_message(
                    admin_user_id,
                    "\n".join(lines),
                    reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons),
                    parse_mode=ParseMode.HTML,
                )
            except Exception as e:
                logger.warning(f"Failed sending description auto-refill notification to Bot Utama: {e}")

    return updated_items
