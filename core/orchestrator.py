"""
Orchestrator / AI Analyzer — Provides intelligent analysis, recommendations,
and automated decision-making without external AI API dependency.

Uses statistical analysis and rule-based logic to:
- Analyze sales trends and demand patterns
- Recommend optimal balance distribution across suppliers
- Alert on low stock / low balance situations
- Predict demand based on historical data
- Generate comprehensive business reports
"""
import html
import logging
from datetime import datetime, timedelta
from typing import Optional
from collections import Counter, defaultdict

from core.database import Database
from core.models import OrchestratorReport, OrderStatus

logger = logging.getLogger("dropship.orchestrator")


class Orchestrator:
    """Smart analysis engine — no external AI needed."""

    def __init__(self, db: Database):
        self.db = db

    async def generate_full_report(self, days: int = 30) -> OrchestratorReport:
        """Generate comprehensive analysis report."""
        report = OrchestratorReport(timestamp=datetime.now())

        # Revenue stats
        stats = await self.db.get_revenue_stats(days)
        report.total_revenue = stats.get("total_revenue", 0)
        report.total_cost = stats.get("total_cost", 0)
        report.total_profit = stats.get("total_profit", 0)

        # Top products
        report.top_products = await self.db.get_top_products(10, days)

        # Low stock alerts
        low_stock = await self.db.get_low_stock_products(threshold=5)
        report.low_stock_alerts = [
            {
                "id": p.id,
                "product": p.display_name(),
                "name": p.name,
                "duration": p.duration,
                "emoji": p.emoji or "📦",
                "stock": p.stock,
                "supplier_id": p.supplier_id,
                "category": p.category,
                "severity": "critical" if p.stock <= 0 else "warning",
            }
            for p in low_stock
        ]

        # Low balance alerts
        suppliers = await self.db.get_all_suppliers()
        report.low_balance_alerts = [
            {
                "supplier": s.name,
                "balance": s.deposit_balance,
                "min_alert": s.min_balance_alert,
                "recommended_deposit": s.recommended_deposit(),
                "severity": "critical" if s.deposit_balance <= 0 else "warning",
            }
            for s in suppliers
            if s.needs_deposit
        ]

        # Generate recommendations
        report.recommendations = await self._generate_recommendations(
            stats, suppliers, low_stock, days
        )

        # Demand forecast
        report.demand_forecast = await self._forecast_demand(days)

        return report

    async def _generate_recommendations(self, stats: dict, suppliers, low_stock,
                                         days: int) -> list[str]:
        """Generate actionable recommendations based on data analysis."""
        recs = []

        # ── Revenue Analysis ───────────────────────────────
        total_revenue = stats.get("total_revenue", 0)
        total_profit = stats.get("total_profit", 0)
        total_orders = stats.get("total_orders", 0)

        if total_orders > 0:
            avg_profit_per_order = total_profit / total_orders
            margin_pct = (total_profit / total_revenue * 100) if total_revenue > 0 else 0

            if margin_pct < 15:
                recs.append(
                    f"⚠️ Margin keuntungan rendah ({margin_pct:.1f}%). "
                    f"Pertimbangkan menaikkan harga jual atau cari supplier lebih murah."
                )
            elif margin_pct > 50:
                recs.append(
                    f"📈 Margin sangat baik ({margin_pct:.1f}%). "
                    f"Bisa pertimbangkan diskon untuk menarik lebih banyak pembeli."
                )

        # ── Balance Analysis ───────────────────────────────
        for supplier in suppliers:
            if supplier.needs_deposit:
                rec_deposit = supplier.recommended_deposit()
                recs.append(
                    f"💰 Deposit saldo ke {supplier.name}: "
                    f"sisa ${supplier.deposit_balance:.2f}, "
                    f"minimum ${supplier.min_balance_alert:.2f}, "
                    f"rekomendasi top-up: ${rec_deposit:.2f}"
                )

            # Check if supplier has high spending but low orders (inefficient)
            if supplier.total_orders > 0:
                avg_cost = supplier.total_spent / supplier.total_orders
                products = await self.db.get_products_by_supplier(supplier.id)
                cheapest = min((p.supplier_price for p in products), default=0)
                if cheapest > 0 and avg_cost > cheapest * 1.5:
                    recs.append(
                        f"📊 Supplier {supplier.name}: rata-rata belanja per order "
                        f"(${avg_cost:.2f}) lebih tinggi dari produk termurah "
                        f"(${cheapest:.2f}). Review produk yang dijual."
                    )

        # ── Stock Analysis ─────────────────────────────────
        if low_stock:
            critical = [p for p in low_stock if p.stock <= 1]
            if critical:
                names = ", ".join(p.display_name() for p in critical[:5])
                recs.append(
                    f"🔴 Produk stok KRITIS (≤1): {names}. "
                    f"Pertimbangkan disable sementara atau hubungi supplier."
                )

        # ── Daily Trend Analysis ───────────────────────────
        daily_stats = await self.db.get_daily_stats(7)
        if len(daily_stats) >= 3:
            recent_avg = sum(d["orders"] for d in daily_stats[:3]) / 3
            older_avg = sum(d["orders"] for d in daily_stats[3:]) / max(len(daily_stats[3:]), 1)
            if older_avg > 0:
                trend = ((recent_avg - older_avg) / older_avg) * 100
                if trend > 20:
                    recs.append(
                        f"🚀 Tren NAIK: order meningkat {trend:.0f}% dalam 3 hari terakhir. "
                        f"Pastikan saldo supplier cukup untuk lonjakan demand!"
                    )
                elif trend < -20:
                    recs.append(
                        f"📉 Tren TURUN: order menurun {abs(trend):.0f}% dalam 3 hari terakhir. "
                        f"Pertimbangkan promo atau diversifikasi produk."
                    )

        # ── Balance Distribution ───────────────────────────
        active_suppliers = [s for s in suppliers if s.enabled]
        if len(active_suppliers) > 1:
            top_seller = await self.db.get_top_products(3, days)
            if top_seller:
                top_supplier_ids = set(tp.get("supplier_id") for tp in top_seller)
                for sup in active_suppliers:
                    if sup.id in top_supplier_ids and sup.needs_deposit:
                        recs.append(
                            f"⭐ Supplier {sup.name} punya produk best-seller tapi "
                            f"saldo rendah! Prioritaskan deposit ke sini."
                        )

        if not recs:
            recs.append("✅ Semua metrik dalam kondisi baik. Bisnis berjalan lancar!")

        return recs

    async def _forecast_demand(self, days: int = 30) -> dict:
        """Simple demand forecasting based on moving averages."""
        forecast = {}

        products = await self.db.get_all_products(enabled_only=True)
        daily_stats = await self.db.get_daily_stats(min(days, 14))

        if daily_stats:
            avg_daily_orders = sum(d["orders"] for d in daily_stats) / len(daily_stats)
            forecast["avg_daily_orders"] = round(avg_daily_orders, 1)
            forecast["projected_weekly"] = round(avg_daily_orders * 7, 0)
            forecast["projected_monthly"] = round(avg_daily_orders * 30, 0)

        # Per-product demand estimate
        top_products = await self.db.get_top_products(20, days)
        product_demand = {}
        for tp in top_products:
            count = tp.get("order_count", 0)
            daily_demand = count / max(days, 1)
            product_demand[tp.get("name", "Unknown")] = {
                "daily_avg": round(daily_demand, 2),
                "weekly_est": round(daily_demand * 7, 1),
                "total_in_period": count,
            }
        forecast["per_product"] = product_demand

        return forecast

    async def get_balance_distribution_advice(self) -> list[dict]:
        """Advise how to distribute balance across suppliers."""
        suppliers = await self.db.get_all_suppliers()
        advice = []

        for supplier in suppliers:
            if not supplier.enabled:
                continue

            products = await self.db.get_products_by_supplier(supplier.id)
            if not products:
                continue

            # Calculate based on product prices and historical demand
            min_price = min(p.supplier_price for p in products)
            max_price = max(p.supplier_price for p in products)
            avg_price = sum(p.supplier_price for p in products) / len(products)

            # Minimum: enough for 3 cheapest orders
            minimum = min_price * 3
            # Recommended: enough for 10 average orders + 30% buffer
            recommended = avg_price * 10 * 1.3
            # Optimal: enough for 20 average orders + 50% buffer
            optimal = avg_price * 20 * 1.5

            needs_topup = supplier.deposit_balance < recommended
            urgency = "critical" if supplier.deposit_balance < minimum else (
                "warning" if supplier.deposit_balance < recommended else "ok"
            )

            advice.append({
                "supplier_id": supplier.id,
                "supplier_name": supplier.name,
                "current_balance": supplier.deposit_balance,
                "minimum_balance": round(minimum, 2),
                "recommended_balance": round(recommended, 2),
                "optimal_balance": round(optimal, 2),
                "needs_topup": needs_topup,
                "topup_amount": round(max(recommended - supplier.deposit_balance, 0), 2),
                "urgency": urgency,
                "product_count": len(products),
                "price_range": f"${min_price:.2f} - ${max_price:.2f}",
            })

        return sorted(advice, key=lambda x: {"critical": 0, "warning": 1, "ok": 2}[x["urgency"]])

    def format_report_html(self, report: OrchestratorReport, usd_rate: Optional[float] = None) -> str:
        """
        Format comprehensive business report in modern Telegram HTML format,
        using sleek blockquote cards (<blockquote> and <blockquote expandable>),
        monospace figures (<code>...</code>), color-coded metrics, and clear hierarchical cards.
        """
        if usd_rate is None or usd_rate <= 0:
            try:
                from core.currency import _CACHED_USD_IDR
                usd_rate = _CACHED_USD_IDR if (_CACHED_USD_IDR and _CACHED_USD_IDR > 10000) else 16300.0
            except Exception:
                usd_rate = 16300.0

        ts_str = report.timestamp.strftime("%d %b %Y • %H:%M")
        lines = [
            "📊 <b>LAPORAN BISNIS &amp; ORCHESTRATOR</b>",
            f"🗓️ <code>{ts_str} WIB</code>",
            "",
            "💵 <b>Kinerja Finansial:</b>",
            "<blockquote>",
        ]

        # Financial card
        rev = report.total_revenue
        cost = report.total_cost
        profit = report.total_profit
        rev_idr = int(round(rev * usd_rate))
        profit_idr = int(round(profit * usd_rate))

        margin = (profit / rev * 100) if rev > 0 else 0.0
        if margin >= 30:
            margin_tag = "🟢 <b>Sangat Sehat</b>"
        elif margin >= 15:
            margin_tag = "🟢 <b>Sehat</b>"
        elif margin >= 5:
            margin_tag = "🟡 <b>Moderat</b>"
        else:
            margin_tag = "🔴 <b>Perlu Evaluasi</b>"

        profit_sign = "+" if profit >= 0 else ""
        lines.append(f"💰 <b>Omset (Revenue):</b> <code>${rev:.2f}</code> <i>(~Rp {rev_idr:,})</i>")
        lines.append(f"💸 <b>Total Modal:</b> <code>${cost:.2f}</code>")
        lines.append(f"📈 <b>Laba Bersih:</b> <code>{profit_sign}${profit:.2f}</code> <i>(~Rp {profit_idr:,})</i>")
        lines.append(f"📊 <b>Margin Laba:</b> <code>{margin:.1f}%</code> • {margin_tag}")
        lines.append("</blockquote>")

        # Top products card
        if report.top_products:
            lines.append("")
            lines.append("🏆 <b>Top Produk Paling Laris:</b>")
            lines.append("<blockquote>")
            medals = ["🥇", "🥈", "🥉", "4️⃣", "5️⃣"]
            for i, tp in enumerate(report.top_products[:5]):
                medal = medals[i] if i < len(medals) else f"{i+1}."
                p_name = html.escape(str(tp.get("name", "Produk")))
                p_emoji = tp.get("emoji") or "✨"
                p_orders = tp.get("order_count", 0)
                p_profit = tp.get("total_profit", 0.0)
                p_sign = "+" if p_profit >= 0 else ""
                lines.append(f"{medal} {p_emoji} <b>{p_name}</b>")
                lines.append(f"   └ <code>{p_orders} pesanan</code> • Profit: <code>{p_sign}${p_profit:.2f}</code>")
                if i < len(report.top_products[:5]) - 1:
                    lines.append("")
            lines.append("</blockquote>")

        # Low stock card
        if report.low_stock_alerts:
            lines.append("")
            lines.append("⚠️ <b>Peringatan Stok Menipis / Habis:</b>")
            lines.append("<blockquote expandable>")
            for alert in report.low_stock_alerts[:6]:
                is_crit = alert.get("severity") == "critical" or alert.get("stock", 0) <= 0
                icon = "🔴" if is_crit else "🟡"
                p_label = html.escape(str(alert.get("product", "Produk")))
                stock_val = alert.get("stock", 0)
                status_label = "HABIS TOTAL" if stock_val <= 0 else "Menipis"
                lines.append(f"{icon} <b>{p_label}</b>")
                lines.append(f"   └ Sisa Stok: <code>{stock_val} unit</code> (<i>{status_label}</i>)")
            lines.append("</blockquote>")

        # Low balance card
        if report.low_balance_alerts:
            lines.append("")
            lines.append("💳 <b>Status Saldo Kas Supplier:</b>")
            lines.append("<blockquote>")
            for alert in report.low_balance_alerts:
                is_crit = alert.get("severity") == "critical" or alert.get("balance", 0.0) <= 0
                icon = "🔴" if is_crit else "🟡"
                sup_name = html.escape(str(alert.get("supplier", "Supplier")))
                bal = alert.get("balance", 0.0)
                min_a = alert.get("min_alert", 0.0)
                rec_dep = alert.get("recommended_deposit", 0.0)
                lines.append(f"{icon} <b>{sup_name}</b>")
                lines.append(f"   └ Saldo: <code>${bal:.2f}</code> • Batas Min: <code>${min_a:.2f}</code>")
                if rec_dep > 0:
                    lines.append(f"   └ Rekomendasi Top-up: <code>+${rec_dep:.2f}</code>")
            lines.append("</blockquote>")

        # Recommendations card
        if report.recommendations:
            lines.append("")
            lines.append("💡 <b>Rekomendasi Aksi Cerdas (AI Insights):</b>")
            lines.append("<blockquote expandable>")
            for rec in report.recommendations:
                # Clean any raw markdown asterisks and escape HTML
                clean_rec = html.escape(str(rec)).replace("*", "")
                lines.append(f"• {clean_rec}")
            lines.append("</blockquote>")

        # Forecast card
        if report.demand_forecast:
            fc = report.demand_forecast
            if "avg_daily_orders" in fc:
                lines.append("")
                lines.append("🔮 <b>Proyeksi &amp; Estimasi Permintaan:</b>")
                lines.append("<blockquote>")
                lines.append(f"📈 <b>Rata-rata Harian:</b> <code>{fc['avg_daily_orders']} order/hari</code>")
                lines.append(f"🗓️ <b>Proyeksi Mingguan:</b> <code>{fc.get('projected_weekly', 0)} order</code>")
                lines.append(f"📅 <b>Proyeksi Bulanan:</b> <code>{fc.get('projected_monthly', 0)} order</code>")
                lines.append("</blockquote>")

        return "\n".join(lines)

    def format_report_text(self, report: OrchestratorReport) -> str:
        """Alias to format_report_html for backwards compatibility."""
        return self.format_report_html(report)
