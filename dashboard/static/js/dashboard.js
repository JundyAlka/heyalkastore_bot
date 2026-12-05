/**
 * Dropship Bot Dashboard — Client-side JavaScript
 * Full control center for products, multi-suppliers, payments, broadcast, and live analytics.
 */

let currentProducts = [];
let cachedOrders = [];
let cachedSuppliers = [];
let currentCategoryFilter = 'all';
let currentSupplierFilter = 'all';
let currentSearchQuery = '';
let currentUsdRate = 16300;

// ── Mobile Drawer & Navigation ──────────────────────────────

function toggleMobileSidebar() {
    const sidebar = document.getElementById('sidebar');
    const overlay = document.getElementById('sidebar-overlay');
    if (sidebar) sidebar.classList.toggle('open');
    if (overlay) overlay.classList.toggle('active');
}

function closeMobileSidebar() {
    const sidebar = document.getElementById('sidebar');
    const overlay = document.getElementById('sidebar-overlay');
    if (sidebar) sidebar.classList.remove('open');
    if (overlay) overlay.classList.remove('active');
}

function setActiveSection(section) {
    if (section === 'promo-canva') section = 'promo-campaign';
    
    // Persist active section so page refresh maintains the exact same view
    try {
        localStorage.setItem('heyalk_active_section', section);
        if (window.history && window.history.replaceState) {
            window.history.replaceState(null, '', '#' + section);
        } else {
            window.location.hash = section;
        }
    } catch(e) {}

    // Update sidebar nav
    document.querySelectorAll('.nav-links li').forEach(li => {
        const a = li.querySelector('a');
        if (a && a.dataset.section === section) {
            li.classList.add('active');
        } else {
            li.classList.remove('active');
        }
    });

    // Update header nav pills
    document.querySelectorAll('.header-nav-pills .nav-pill').forEach(btn => {
        if (btn.dataset.section === section) {
            btn.classList.add('active');
            btn.scrollIntoView({ behavior: 'smooth', block: 'nearest', inline: 'center' });
        } else {
            btn.classList.remove('active');
        }
    });

    // Update bottom nav
    document.querySelectorAll('.bottom-nav a').forEach(a => {
        if (a.dataset.section === section) {
            a.classList.add('active');
        } else {
            a.classList.remove('active');
        }
    });

    // Show section
    document.querySelectorAll('.section').forEach(s => s.classList.remove('active'));
    const target = document.getElementById(`section-${section}`);
    if (target) target.classList.add('active');

    // Update title
    const titles = {
        overview: 'Overview & Live Status',
        products: 'Katalog Produk & Harga',
        suppliers: 'Mitra Supplier',
        'smart-router': 'Smart Router & Dynamic Failover Antar-Supplier',
        settings: 'Pembayaran & Toko',
        broadcast: 'Siaran Channel',
        orders: 'Riwayat Pesanan',
        interactions: 'Deteksi Interaksi Pembeli (Realtime Radar)',
        analytics: 'Analisis Omset',
        orchestrator: 'Orchestrator AI',
        'bot-panels': 'Kustomisasi Panel & Menu Bot Store',
        'promo-campaign': 'Campaign Promo',
        'promo-canva': 'Campaign Promo',
    };
    const titleEl = document.getElementById('page-title');
    if (titleEl) titleEl.textContent = titles[section] || section;

    // Load data for section
    loadSectionData(section);
    closeMobileSidebar();
}

function switchSectionMobile(section, link) {
    setActiveSection(section);
}

document.querySelectorAll('.nav-links a').forEach(link => {
    link.addEventListener('click', (e) => {
        e.preventDefault();
        const section = link.dataset.section;
        if (section) setActiveSection(section);
    });
});

// ── Data Loading Helper ─────────────────────────────────────

async function fetchAPI(endpoint, options = {}) {
    try {
        const res = await fetch(`/api/${endpoint}`, options);
        return await res.json();
    } catch (err) {
        console.error(`API error (${endpoint}):`, err);
        return null;
    }
}

async function loadSectionData(section) {
    switch (section) {
        case 'overview':
            await loadOverview();
            break;
        case 'products':
            await loadProducts();
            break;
        case 'suppliers':
            await loadSuppliers();
            break;
        case 'smart-router':
            await loadSmartRouter();
            break;
        case 'settings':
            await loadPaymentSettings();
            await loadCanvaPromoSettings();
            break;
        case 'promo-campaign':
        case 'promo-canva':
            await loadPromoCampaignSettings();
            break;
        case 'bot-panels':
            await loadBotPanelsSettings();
            break;
        case 'broadcast':
            await loadBroadcastSection();
            break;
        case 'orders':
            await loadOrders();
            break;
        case 'interactions':
            await loadInteractions();
            break;
        case 'analytics':
            await loadAnalytics();
            break;
        case 'orchestrator':
            await loadOrchestrator();
            break;
    }
    updateTimestamp();
}

// ── 1. Overview (Finovate Rich Dashboard) ───────────────────

let overviewCashFlowInstance = null;
let overviewCategoryInstance = null;
let overviewOrderInstance = null;

function getAuroraChartPalette() {
    if (window.AuroraTheme && typeof window.AuroraTheme.getChartTokens === 'function') {
        return window.AuroraTheme.getChartTokens();
    }
    const isDark = document.documentElement.getAttribute('data-theme') !== 'light';
    return {
        isDark,
        text: isDark ? '#94a3b8' : '#475569',
        title: isDark ? '#f8fafc' : '#0f172a',
        grid: isDark ? 'rgba(148, 184, 255, 0.08)' : 'rgba(15, 23, 42, 0.06)',
        tooltipBg: isDark ? 'rgba(8, 14, 34, 0.96)' : 'rgba(255, 255, 255, 0.98)',
        tooltipBorder: isDark ? 'rgba(96, 165, 250, 0.30)' : 'rgba(37, 84, 232, 0.20)',
        tooltipTitle: isDark ? '#f8fafc' : '#0f172a',
        tooltipBody: isDark ? '#cbd5e1' : '#334155',
        donutBorder: isDark ? '#0b1226' : '#ffffff',
        accent: isDark ? '#3b82f6' : '#2554e8',
        cyan: isDark ? '#38bdf8' : '#0284c7',
        purple: isDark ? '#818cf8' : '#6366f1',
        green: isDark ? '#10b981' : '#059669',
        emptyDonut: isDark ? '#1e293b' : '#e2e8f0',
    };
}

function initOverviewCashFlowChart(labels, revenueData, expenseData) {
    const canvas = document.getElementById('overviewCashFlowChart');
    if (!canvas || typeof Chart === 'undefined') return;

    if (overviewCashFlowInstance) overviewCashFlowInstance.destroy();

    const t = getAuroraChartPalette();
    const ctx = canvas.getContext('2d');
    const revGrad = createGradientFill(ctx, 'rgba(56, 189, 248, 0.24)', 'rgba(56, 189, 248, 0.0)');
    const expGrad = createGradientFill(ctx, 'rgba(129, 140, 248, 0.18)', 'rgba(129, 140, 248, 0.0)');

    overviewCashFlowInstance = new Chart(ctx, {
        type: 'line',
        data: {
            labels: labels,
            datasets: [
                {
                    label: 'Omset Penjualan (Income)',
                    data: revenueData,
                    borderColor: t.cyan,
                    backgroundColor: revGrad,
                    borderWidth: 2.2,
                    fill: true,
                    tension: 0.4,
                    pointRadius: 0,
                    pointHitRadius: 20,
                    pointBackgroundColor: t.cyan,
                    pointBorderColor: t.donutBorder,
                    pointBorderWidth: 2,
                    pointHoverRadius: 5,
                },
                {
                    label: 'Modal Supplier (Cost HPP)',
                    data: expenseData,
                    borderColor: t.purple,
                    backgroundColor: expGrad,
                    borderWidth: 2,
                    fill: true,
                    tension: 0.4,
                    pointRadius: 0,
                    pointHitRadius: 20,
                    pointBackgroundColor: t.purple,
                    pointBorderColor: t.donutBorder,
                    pointBorderWidth: 2,
                    pointHoverRadius: 5,
                },
            ],
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            interaction: { mode: 'index', intersect: false },
            plugins: {
                legend: { display: false },
                tooltip: {
                    backgroundColor: t.tooltipBg,
                    borderColor: t.tooltipBorder,
                    titleColor: t.tooltipTitle,
                    bodyColor: t.tooltipBody,
                    borderWidth: 1,
                    cornerRadius: 10,
                    padding: 12,
                    boxPadding: 5,
                    usePointStyle: true,
                    titleFont: { family: "'Plus Jakarta Sans', sans-serif", weight: '700', size: 12 },
                    bodyFont: { family: "'Inter', sans-serif", size: 12 },
                    callbacks: {
                        label: ctx => ` ${ctx.dataset.label}: Rp ${ctx.parsed.y.toLocaleString('id-ID')}`,
                    },
                },
            },
            scales: {
                x: {
                    border: { display: false },
                    grid: { display: false },
                    ticks: {
                        color: t.text,
                        font: { family: "'Inter', sans-serif", size: 10.5 },
                        maxRotation: 0,
                        minRotation: 0,
                        autoSkip: true,
                        maxTicksLimit: 7,
                        padding: 8,
                    },
                },
                y: {
                    beginAtZero: true,
                    suggestedMax: 100000,
                    border: { display: false },
                    grid: { color: t.grid, tickLength: 0 },
                    ticks: {
                        color: t.text,
                        maxTicksLimit: 5,
                        padding: 10,
                        callback: v => v === 0 ? 'Rp 0' : v >= 1000000 ? 'Rp ' + (v / 1000000).toFixed(1).replace(/\.0$/, '') + 'jt' : v >= 1000 ? 'Rp ' + (v / 1000).toFixed(0) + 'rb' : 'Rp ' + v,
                        font: { family: "'JetBrains Mono', monospace", size: 10.5 },
                    },
                },
            },
        },
    });
}

function initOverviewCategoryChart(categories, counts) {
    const canvas = document.getElementById('overviewCategoryChart');
    if (!canvas || typeof Chart === 'undefined') return;

    if (overviewCategoryInstance) overviewCategoryInstance.destroy();

    const t = getAuroraChartPalette();
    const ctx = canvas.getContext('2d');
    const colors = ['#3b82f6', '#38bdf8', '#818cf8', '#10b981', '#a855f7', '#f59e0b', '#ec4899'];
    const total = counts.reduce((a, b) => a + b, 0);

    overviewCategoryInstance = new Chart(ctx, {
        type: 'doughnut',
        data: {
            labels: categories,
            datasets: [{
                data: counts,
                backgroundColor: colors.slice(0, categories.length),
                borderColor: t.donutBorder,
                borderWidth: 2,
                borderRadius: 5,
                spacing: 2,
                hoverOffset: 5,
            }],
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            cutout: '76%',
            plugins: {
                legend: {
                    position: 'bottom',
                    labels: { color: t.text, padding: 10, font: { family: "'Inter', sans-serif", size: 10.5 }, usePointStyle: true, pointStyle: 'circle', boxWidth: 7 },
                },
                tooltip: {
                    backgroundColor: t.tooltipBg,
                    borderColor: t.tooltipBorder,
                    titleColor: t.tooltipTitle,
                    bodyColor: t.tooltipBody,
                    borderWidth: 1,
                    cornerRadius: 10,
                    padding: 10,
                },
            },
        },
        plugins: [{
            id: 'overviewCenterCat',
            afterDraw(chart) {
                const pal = getAuroraChartPalette();
                const { width, height, ctx } = chart;
                ctx.save();
                ctx.textAlign = 'center';
                ctx.textBaseline = 'middle';
                const cx = width / 2;
                const cy = height / 2 - 14;
                ctx.font = "800 19px 'Plus Jakarta Sans', 'Inter', sans-serif";
                ctx.fillStyle = pal.title;
                ctx.fillText(total, cx, cy - 4);
                ctx.font = "600 9px 'Inter', sans-serif";
                ctx.fillStyle = pal.text;
                ctx.fillText('PRODUK', cx, cy + 13);
                ctx.restore();
            },
        }],
    });
}

function initOverviewOrderDonut(delivered, pending, processing, failed) {
    const canvas = document.getElementById('overviewOrderDonutChart');
    if (!canvas || typeof Chart === 'undefined') return;

    if (overviewOrderInstance) overviewOrderInstance.destroy();

    const t = getAuroraChartPalette();
    const ctx = canvas.getContext('2d');
    const total = delivered + pending + processing + failed;

    overviewOrderInstance = new Chart(ctx, {
        type: 'doughnut',
        data: {
            labels: ['Sukses', 'Menunggu', 'Proses', 'Gagal'],
            datasets: [{
                data: [delivered, pending, processing, failed],
                backgroundColor: ['#10b981', '#f59e0b', '#3b82f6', '#f43f5e'],
                borderColor: t.donutBorder,
                borderWidth: 2,
                borderRadius: 5,
                spacing: 2,
                hoverOffset: 5,
            }],
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            cutout: '76%',
            plugins: {
                legend: {
                    position: 'bottom',
                    labels: { color: t.text, padding: 10, font: { family: "'Inter', sans-serif", size: 10.5 }, usePointStyle: true, pointStyle: 'circle', boxWidth: 7 },
                },
                tooltip: {
                    backgroundColor: t.tooltipBg,
                    borderColor: t.tooltipBorder,
                    titleColor: t.tooltipTitle,
                    bodyColor: t.tooltipBody,
                    borderWidth: 1,
                    cornerRadius: 10,
                    padding: 10,
                },
            },
        },
        plugins: [{
            id: 'overviewCenterOrder',
            afterDraw(chart) {
                const pal = getAuroraChartPalette();
                const { width, height, ctx } = chart;
                ctx.save();
                ctx.textAlign = 'center';
                ctx.textBaseline = 'middle';
                const cx = width / 2;
                const cy = height / 2 - 14;
                ctx.font = "800 19px 'Plus Jakarta Sans', 'Inter', sans-serif";
                ctx.fillStyle = pal.title;
                ctx.fillText(total, cx, cy - 4);
                ctx.font = "600 9px 'Inter', sans-serif";
                ctx.fillStyle = pal.text;
                ctx.fillText('ORDERS', cx, cy + 13);
                ctx.restore();
            },
        }],
    });
}

async function loadOverview(days = 30) {
    const [stats, report, summary, products, currData] = await Promise.all([
        fetchAPI(`stats?days=${days}`),
        fetchAPI('report'),
        fetchAPI('system/summary'),
        fetchAPI('products'),
        fetchAPI('currency/rate'),
    ]);

    const rate = currData?.rate || currentUsdRate || 16300;
    currentUsdRate = rate;

    // Update Live Rate element
    const rateEl = document.getElementById('header-usd-rate');
    if (rateEl) rateEl.textContent = `1 USD = Rp ${Math.round(rate).toLocaleString('id-ID')}`;

    const summaryData = stats?.summary || {};
    const revUsd = summaryData.total_revenue || 0;
    const profUsd = summaryData.total_profit || 0;
    const ordersCount = summaryData.total_orders || 0;
    const revIdr = Math.round(revUsd * rate);
    const profIdr = Math.round(profUsd * rate);
    const costUsd = Math.max(0, revUsd - profUsd);
    const costIdr = Math.round(costUsd * rate);

    // 1. Update 4 Finovate Stat Cards
    const revIdrEl = document.getElementById('stat-revenue-idr');
    const revUsdEl = document.getElementById('stat-revenue');
    if (revIdrEl) revIdrEl.textContent = `Rp ${revIdr.toLocaleString('id-ID')}`;
    if (revUsdEl) revUsdEl.textContent = `$${revUsd.toFixed(2)} USD`;

    const profIdrEl = document.getElementById('stat-profit-idr');
    const profUsdEl = document.getElementById('stat-profit');
    if (profIdrEl) profIdrEl.textContent = `Rp ${profIdr.toLocaleString('id-ID')}`;
    if (profUsdEl) profUsdEl.textContent = `$${profUsd.toFixed(2)} USD`;

    const ordEl = document.getElementById('stat-orders');
    if (ordEl) ordEl.textContent = `${ordersCount} Pesanan`;

    // 2. Update Profit & Loss Summary Card
    const pnlRev = document.getElementById('pnl-revenue');
    const pnlExp = document.getElementById('pnl-expenses');
    const pnlGross = document.getElementById('pnl-gross');
    const pnlRate = document.getElementById('pnl-rate-val');
    const pnlNet = document.getElementById('pnl-net');

    const marginPct = revIdr > 0 ? ((profIdr / revIdr) * 100).toFixed(1) : 0;
    if (pnlRev) pnlRev.innerHTML = `Rp ${revIdr.toLocaleString('id-ID')} <small style="color:#8b95b0;font-size:11px;">($${revUsd.toFixed(2)})</small>`;
    if (pnlExp) pnlExp.innerHTML = `Rp ${costIdr.toLocaleString('id-ID')} <small style="color:#8b95b0;font-size:11px;">($${costUsd.toFixed(2)})</small>`;
    if (pnlGross) pnlGross.innerHTML = `Rp ${profIdr.toLocaleString('id-ID')} <span class="pnl-badge-up">${marginPct}% Margin</span>`;
    if (pnlRate) pnlRate.textContent = `Rp ${Math.round(rate).toLocaleString('id-ID')} / $1`;
    if (pnlNet) pnlNet.textContent = `Rp ${profIdr.toLocaleString('id-ID')}`;

    // 3. Render Cash Flow Area Chart with 100% REAL database records
    const dailyMap = {};
    if (stats?.daily && Array.isArray(stats.daily)) {
        stats.daily.forEach(row => {
            dailyMap[row.date] = {
                revenue: Number(row.revenue || 0) * rate,
                cost: Number(row.cost || 0) * rate,
                profit: Number(row.profit || 0) * rate,
                orders: Number(row.orders || 0),
            };
        });
    }

    const labels = [];
    const revData = [];
    const expData = [];
    const today = new Date();
    for (let i = days - 1; i >= 0; i--) {
        const d = new Date(today);
        d.setDate(d.getDate() - i);
        const yyyy = d.getFullYear();
        const mm = String(d.getMonth() + 1).padStart(2, '0');
        const dd = String(d.getDate()).padStart(2, '0');
        const dateKey = `${yyyy}-${mm}-${dd}`;

        labels.push(d.toLocaleDateString('id-ID', { day: '2-digit', month: 'short' }));
        const dayRow = dailyMap[dateKey];
        if (dayRow) {
            revData.push(Math.round(dayRow.revenue));
            expData.push(Math.round(dayRow.cost));
        } else {
            revData.push(0);
            expData.push(0);
        }
    }
    initOverviewCashFlowChart(labels, revData, expData);

    // 4. Render Category Donut Chart
    if (products && Array.isArray(products)) {
        const catMap = {};
        products.forEach(p => {
            const cat = p.category || 'Lainnya';
            catMap[cat] = (catMap[cat] || 0) + 1;
        });
        const sorted = Object.entries(catMap).sort((a, b) => b[1] - a[1]).slice(0, 6);
        initOverviewCategoryChart(sorted.map(s => s[0]), sorted.map(s => s[1]));
    }

    // 5. Render Order Status Donut Chart with REAL database counts
    const delivered = Number(summaryData.delivered_count || 0);
    const pending = Number(summaryData.pending_count || 0);
    const processing = Number(summaryData.processing_count || 0);
    const failed = Number(summaryData.failed_count || 0);
    initOverviewOrderDonut(delivered, pending, processing, failed);

    // 6. Update Supplier Balance Allocation Bars
    if (summary) {
        const dcBal = summary.digitalcore?.balance || 0;
        const primeBal = summary.prime_digital?.balance || 0;
        const dcBar = document.getElementById('alloc-dc-bar');
        const primeBar = document.getElementById('alloc-prime-bar');
        const dcVal = document.getElementById('alloc-dc-val');
        const primeVal = document.getElementById('alloc-prime-val');

        const blazeBal = summary.blaze_ott?.balance || 0;
        const nexvoraBal = summary.nexvora?.balance || 0;
        const nanolaromaBal = summary.nanolaroma?.balance || 0;
        const blazeBar = document.getElementById('alloc-blaze-bar');
        const nexvoraBar = document.getElementById('alloc-nexvora-bar');
        const nanolaromaBar = document.getElementById('alloc-nanolaroma-bar');
        const blazeVal = document.getElementById('alloc-blaze-val');
        const nexvoraVal = document.getElementById('alloc-nexvora-val');
        const nanolaromaVal = document.getElementById('alloc-nanolaroma-val');

        if (dcVal) dcVal.textContent = `$${dcBal.toFixed(2)}`;
        if (primeVal) primeVal.textContent = `$${primeBal.toFixed(2)}`;
        if (blazeVal) blazeVal.textContent = `$${blazeBal.toFixed(2)}`;
        if (nexvoraVal) nexvoraVal.textContent = `$${nexvoraBal.toFixed(2)}`;
        if (nanolaromaVal) nanolaromaVal.textContent = `$${nanolaromaBal.toFixed(2)}`;

        if (dcBar) dcBar.style.width = `${Math.min(100, Math.max(10, (dcBal / 25) * 100))}%`;
        if (primeBar) primeBar.style.width = `${Math.min(100, Math.max(10, (primeBal / 50) * 100))}%`;
        if (blazeBar) blazeBar.style.width = `${Math.min(100, Math.max(10, (blazeBal / 25) * 100))}%`;
        if (nexvoraBar) nexvoraBar.style.width = `${Math.min(100, Math.max(10, (nexvoraBal / 25) * 100))}%`;
        if (nanolaromaBar) nanolaromaBar.style.width = `${Math.min(100, Math.max(10, (nanolaromaBal / 25) * 100))}%`;

        // Live Hub Cards
        if (summary.digitalcore) {
            const hubDcBal = document.getElementById('hub-dc-bal');
            const hubDcProds = document.getElementById('hub-dc-prods');
            if (hubDcBal) hubDcBal.textContent = `$${dcBal.toFixed(2)}`;
            if (hubDcProds) hubDcProds.textContent = `${summary.digitalcore.product_count || 0} item`;
        }
        if (summary.prime_digital) {
            const hubPrimeBal = document.getElementById('hub-prime-bal');
            const hubPrimeProds = document.getElementById('hub-prime-prods');
            if (hubPrimeBal) hubPrimeBal.textContent = `$${primeBal.toFixed(2)}`;
            if (hubPrimeProds) hubPrimeProds.textContent = `${summary.prime_digital.product_count || 0} item`;
        }
        if (summary.blaze_ott) {
            const hubBlazeBal = document.getElementById('hub-blaze-bal');
            const hubBlazeProds = document.getElementById('hub-blaze-prods');
            const bBal = summary.blaze_ott.balance || 0;
            if (hubBlazeBal) hubBlazeBal.textContent = `$${bBal.toFixed(2)}`;
            if (hubBlazeProds) hubBlazeProds.textContent = `${summary.blaze_ott.product_count || 0} item`;
        }
        if (summary.nexvora) {
            const hubNxBal = document.getElementById('hub-nexvora-bal');
            const hubNxProds = document.getElementById('hub-nexvora-prods');
            const nxBal = summary.nexvora.balance || 0;
            if (hubNxBal) hubNxBal.textContent = `$${nxBal.toFixed(2)}`;
            if (hubNxProds) hubNxProds.textContent = `${summary.nexvora.product_count || 0} item`;
        }
        if (summary.nanolaroma) {
            const hubNlBal = document.getElementById('hub-nanolaroma-bal');
            const hubNlProds = document.getElementById('hub-nanolaroma-prods');
            const hubNlStatus = document.getElementById('hub-nanolaroma-status');
            const nlBal = summary.nanolaroma.balance || 0;
            if (hubNlBal) hubNlBal.textContent = `$${nlBal.toFixed(2)}`;
            if (hubNlProds) hubNlProds.textContent = `${summary.nanolaroma.product_count || 0} item`;
            if (hubNlStatus) {
                if (summary.nanolaroma.connected) {
                    hubNlStatus.className = 'badge badge-success';
                    hubNlStatus.innerHTML = '<span class="live-micro-dot" aria-hidden="true"></span> Live';
                } else {
                    hubNlStatus.className = 'badge badge-warning';
                    hubNlStatus.textContent = 'Key Needed';
                }
            }
        }
        if (summary.autosync) {
            const lastSync = document.getElementById('hub-last-sync');
            if (lastSync) lastSync.textContent = summary.autosync.last_sync || 'Baru saja';
            const sidebarDesc = document.getElementById('sidebar-sync-interval-desc');
            const intervalMin = summary.autosync.interval_minutes || 60;
            if (sidebarDesc) sidebarDesc.textContent = `Sinkronisasi multi-supplier aktif otomatis tiap ${intervalMin} menit.`;
        }
    }

    // 7. Recommendations Card
    const container = document.getElementById('recommendations');
    if (container) {
        if (report?.recommendations && report.recommendations.length > 0) {
            container.innerHTML = report.recommendations.map(rec => {
                let cls = '';
                if (rec.includes('🔴') || rec.includes('KRITIS')) cls = 'critical';
                else if (rec.includes('⚠️') || rec.includes('WARNING')) cls = 'warning';
                return `<div class="recommendation-item ${cls}">${rec}</div>`;
            }).join('');
        } else {
            container.innerHTML = `
                <div style="background: rgba(16, 185, 129, 0.08); border: 1px solid rgba(16, 185, 129, 0.25); border-radius: 8px; padding: 14px; text-align: center; color: #34d399; font-size: 13px;">
                    ✅ <b>Semua Sistem Optimal:</b> Seluruh produk memiliki stok cukup dan saldo upstream supplier dalam batas aman.
                </div>
            `;
        }
    }

    // Update Executive Briefing notification badge
    updateNotificationBadge();
}

function changeOverviewChartRange(days) {
    loadOverview(parseInt(days));
}

// ── Global Instant Real-Time Search & Live Dropdown ─────────

function focusSearch() {
    const input = document.getElementById('global-search-input');
    if (input) {
        input.focus();
        if (input.value) {
            handleGlobalSearch({ target: input });
        }
    }
}

function updateSearchKbd(val) {
    const kbd = document.getElementById('global-search-kbd');
    if (!kbd) return;
    if (val && val.length > 0) {
        kbd.textContent = '✕';
        kbd.title = 'Bersihkan pencarian (Esc)';
        kbd.style.cursor = 'pointer';
        kbd.style.color = '#f87171';
    } else {
        kbd.textContent = 'Ctrl+K';
        kbd.title = 'Tekan Ctrl+K untuk cari';
        kbd.style.cursor = 'pointer';
        kbd.style.color = '#8b95b0';
    }
}

function onSearchKbdClick(e) {
    if (e) e.stopPropagation();
    const kbd = document.getElementById('global-search-kbd');
    if (kbd && kbd.textContent === '✕') {
        clearGlobalSearch();
    } else {
        focusSearch();
    }
}

function clearGlobalSearch() {
    const globalInput = document.getElementById('global-search-input');
    const prodSearch = document.getElementById('prod-search');
    if (globalInput) globalInput.value = '';
    if (prodSearch) prodSearch.value = '';
    currentSearchQuery = '';
    updateSearchKbd('');
    closeSearchDropdown();
    renderProductsTable();
    filterOrdersTable('');
    focusSearch();
}

function closeSearchDropdown() {
    const dropdown = document.getElementById('global-search-dropdown');
    if (dropdown) {
        dropdown.classList.remove('active');
        dropdown.innerHTML = '';
    }
}

function escapeHtml(str) {
    if (!str) return '';
    return String(str)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;');
}

function highlightMatch(text, query) {
    if (!text) return '';
    const safeText = escapeHtml(String(text));
    if (!query || !query.trim()) return safeText;
    const q = query.trim().replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    const regex = new RegExp(`(${q})`, 'gi');
    return safeText.replace(regex, '<span class="search-highlight">$1</span>');
}

function handleGlobalSearch(e) {
    const input = document.getElementById('global-search-input');
    const raw = (e && e.target && e.target.value !== undefined) ? e.target.value : (input ? input.value : '');
    const q = raw.trim().toLowerCase();

    currentSearchQuery = raw;
    updateSearchKbd(raw);

    // Sync input with in-page catalog search bar if present
    const prodSearch = document.getElementById('prod-search');
    if (prodSearch && prodSearch.value !== raw) {
        prodSearch.value = raw;
    }

    // Handle Keyboard shortcuts inside input
    if (e && e.key === 'Escape') {
        closeSearchDropdown();
        return;
    }

    if (e && e.key === 'Enter') {
        closeSearchDropdown();
        setActiveSection('products');
        renderProductsTable();
        return;
    }

    // Check currently active section to instantly filter active view
    const isProductsActive = document.getElementById('section-products')?.classList.contains('active');
    const isOrdersActive = document.getElementById('section-orders')?.classList.contains('active');

    if (isProductsActive) {
        renderProductsTable();
    }
    if (isOrdersActive) {
        filterOrdersTable(q);
    }

    // Populate and show floating dropdown
    const dropdown = document.getElementById('global-search-dropdown');
    if (!dropdown) return;

    if (!q) {
        dropdown.classList.remove('active');
        dropdown.innerHTML = '';
        return;
    }

    // Search Products
    const matchedProducts = (currentProducts || []).filter(p => {
        const name = (p.name || '').toLowerCase();
        const cat = (p.category || '').toLowerCase();
        const dur = (p.duration || '').toLowerCase();
        const sup = (p.supplier_id || '').toLowerCase();
        return name.includes(q) || cat.includes(q) || dur.includes(q) || sup.includes(q);
    }).slice(0, 5);

    // Search Orders
    const matchedOrders = (cachedOrders || []).filter(o => {
        const ordId = ('#ord-' + String(o.id)).toLowerCase();
        const numId = String(o.id);
        const user = (o.customer_username || '').toLowerCase();
        const prod = (o.product_name || '').toLowerCase();
        return ordId.includes(q) || numId.includes(q) || user.includes(q) || prod.includes(q);
    }).slice(0, 3);

    // Search Suppliers
    const matchedSuppliers = (cachedSuppliers || []).filter(s => {
        const name = (s.name || '').toLowerCase();
        const bot = (s.bot_username || '').toLowerCase();
        const sid = (s.id || '').toLowerCase();
        return name.includes(q) || bot.includes(q) || sid.includes(q);
    }).slice(0, 2);

    const totalMatches = matchedProducts.length + matchedOrders.length + matchedSuppliers.length;

    if (totalMatches === 0) {
        dropdown.innerHTML = `
            <div class="search-no-results">
                <div style="font-size: 24px;">🔍</div>
                <div style="font-size: 13px; font-weight: 600; color: var(--aurora-text);">Tidak ada hasil ditemukan</div>
                <div style="font-size: 11px;">Tidak ada produk, order, atau supplier yang cocok dengan "<b>${escapeHtml(raw)}</b>"</div>
            </div>
        `;
        dropdown.classList.add('active');
        return;
    }

    let html = '';

    // Group 1: Products
    if (matchedProducts.length > 0) {
        html += `<div class="search-group-header">📦 Produk Katalog (${matchedProducts.length})</div>`;
        matchedProducts.forEach(p => {
            const supplierBadge = p.supplier_id === 'prime_digital'
                ? '<span class="search-item-badge badge-prime">Prime</span>'
                : p.supplier_id === 'digitalcore'
                ? '<span class="search-item-badge badge-dc">DC</span>'
                : p.supplier_id === 'blaze_ott'
                ? '<span class="search-item-badge" style="background:rgba(249,115,22,0.18);color:#fb923c;">Blaze</span>'
                : p.supplier_id === 'nexvora'
                ? '<span class="search-item-badge" style="background:rgba(16,185,129,0.18);color:#34d399;">Nexvora</span>'
                : p.supplier_id === 'nanolaroma'
                ? '<span class="search-item-badge" style="background:rgba(236,72,153,0.18);color:#f472b6;">Nanolaroma</span>'
                : '';
            const rate = p.usd_rate || currentUsdRate || 16300;
            const priceIdr = p.price_idr || (Math.ceil(p.our_price * rate / 1000.0) * 1000);
            const priceStr = 'Rp ' + priceIdr.toLocaleString('id-ID');
            const stockColor = p.stock > 5 ? '#34d399' : (p.stock > 0 ? '#fbbf24' : '#fb7185');
            const stockText = p.stock > 0 ? `${p.stock} unit` : 'Habis';

            html += `
                <div class="search-result-item" onclick="selectProductResult(${p.id})">
                    <div class="search-item-icon">${p.emoji || '📦'}</div>
                    <div class="search-item-info">
                        <div class="search-item-title">${highlightMatch(p.name, q)} ${supplierBadge}</div>
                        <div class="search-item-meta">${escapeHtml(p.category || 'Umum')}${p.duration ? ' • ' + escapeHtml(p.duration) : ''} • <b style="color: #60a5fa;">${priceStr}</b> • <span style="color: ${stockColor}; font-weight: 600;">${stockText}</span></div>
                    </div>
                    <span style="font-size: 11px; color: #818cf8; font-weight: 600;">Lihat ➔</span>
                </div>
            `;
        });
    }

    // Group 2: Orders
    if (matchedOrders.length > 0) {
        html += `<div class="search-group-header">🧾 Riwayat Pesanan (${matchedOrders.length})</div>`;
        matchedOrders.forEach(o => {
            const st = STATUS_LABELS[o.status] || { text: o.status, color: '#94a3b8' };
            html += `
                <div class="search-result-item" onclick="selectOrderResult(${o.id})">
                    <div class="search-item-icon">🧾</div>
                    <div class="search-item-info">
                        <div class="search-item-title">
                            ${highlightMatch('#ORD-' + String(o.id).padStart(6, '0'), q)}
                            <span style="font-size: 10px; color: ${st.color}; font-weight: 600; margin-left: 6px;">${st.text}</span>
                        </div>
                        <div class="search-item-meta">@${highlightMatch(o.customer_username || 'ID:' + o.customer_id, q)} • ${highlightMatch(o.product_name || 'Produk', q)}</div>
                    </div>
                    <span style="font-size: 11px; color: #818cf8; font-weight: 600;">Buka ➔</span>
                </div>
            `;
        });
    }

    // Group 3: Suppliers
    if (matchedSuppliers.length > 0) {
        html += `<div class="search-group-header">🏪 Mitra Supplier (${matchedSuppliers.length})</div>`;
        matchedSuppliers.forEach(s => {
            html += `
                <div class="search-result-item" onclick="selectSupplierResult('${s.id}')">
                    <div class="search-item-icon">🏪</div>
                    <div class="search-item-info">
                        <div class="search-item-title">${highlightMatch(s.name, q)} <span class="search-item-badge badge-dc">${s.id}</span></div>
                        <div class="search-item-meta">${escapeHtml(s.bot_username)} • Saldo: <b style="color: #34d399;">$${(s.balance || 0).toFixed(2)}</b></div>
                    </div>
                    <span style="font-size: 11px; color: #818cf8; font-weight: 600;">Atur ➔</span>
                </div>
            `;
        });
    }

    dropdown.innerHTML = html;
    dropdown.classList.add('active');
}

function selectProductResult(prodId) {
    closeSearchDropdown();
    setActiveSection('products');

    const p = (currentProducts || []).find(item => item.id === prodId);
    if (p) {
        currentSearchQuery = p.name;
        const globalInput = document.getElementById('global-search-input');
        const prodSearch = document.getElementById('prod-search');
        if (globalInput) globalInput.value = p.name;
        if (prodSearch) prodSearch.value = p.name;
        updateSearchKbd(p.name);
        renderProductsTable();
    }

    setTimeout(() => {
        const row = document.getElementById(`prod-row-${prodId}`) || document.getElementById(`mob-line-${prodId}`);
        if (row) {
            row.scrollIntoView({ behavior: 'smooth', block: 'center' });
            row.classList.remove('row-highlight-pulse');
            void row.offsetWidth;
            row.classList.add('row-highlight-pulse');
        }
    }, 200);
}

function selectOrderResult(orderId) {
    closeSearchDropdown();
    setActiveSection('orders');
    setTimeout(() => {
        const row = document.getElementById(`order-row-${orderId}`);
        if (row) {
            row.scrollIntoView({ behavior: 'smooth', block: 'center' });
            row.classList.remove('row-highlight-pulse');
            void row.offsetWidth;
            row.classList.add('row-highlight-pulse');
        }
    }, 200);
}

function selectSupplierResult(supId) {
    closeSearchDropdown();
    setActiveSection('suppliers');
    setTimeout(() => {
        const card = document.getElementById(`sup-card-${supId}`);
        if (card) {
            card.scrollIntoView({ behavior: 'smooth', block: 'center' });
            card.classList.remove('row-highlight-pulse');
            void card.offsetWidth;
            card.classList.add('row-highlight-pulse');
        }
    }, 200);
}

// Global click outside to dismiss search dropdown
document.addEventListener('click', (e) => {
    const searchWrap = document.querySelector('.top-search-wrap');
    const dropdown = document.getElementById('global-search-dropdown');
    if (dropdown && searchWrap && !searchWrap.contains(e.target)) {
        closeSearchDropdown();
    }
});

// Shortcut: Ctrl+K or Cmd+K
document.addEventListener('keydown', (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        focusSearch();
    }
    if (e.key === 'Escape') {
        closeSearchDropdown();
    }
});

// ── 2. Products ─────────────────────────────────────────────

async function loadProducts() {
    updateProductViewModeUI();
    const products = await fetchAPI('products');
    if (!products) return;
    
    currentProducts = products;
    renderProductsTable();
    if (currentProductViewMode === 'canvas') {
        renderProductsCanvas();
    }
}

// ── Multi-Supplier Comparator State & Logic ───────────────────
let isMultiSupplierOnlyFilter = false;
let currentCompareSearchQuery = '';
let currentCompareFilterView = 'all';

function cleanCompareBrandName(name) {
    let s = (name || '').replace(/<[^>]+>/g, ' ').toLowerCase();
    // Normalize common brand variations
    s = s.replace(/\bnord\s*vpn\b/g, 'nordvpn');
    s = s.replace(/\bexpress\s*vpn\b/g, 'expressvpn');
    s = s.replace(/\bduo\s*lingo\b/g, 'duolingo');
    s = s.replace(/\byoutube\s*premium\b/g, 'youtube');
    s = s.replace(/\bcap\s*cut\b/g, 'capcut');
    s = s.replace(/\bms\s*365\b|\bmicrosoft\s*office\s*365\b|\boffice\s*365\b/g, 'ms365');

    // Remove brackets and parentheses content like (link), (500 invitations), [KEY]
    s = s.replace(/\[.*?\]|\(.*?\)|\{.*?\}/g, ' ');

    // Remove supplier noise words while preserving plan/tier nouns (business, plus, admin, family, premium, fan, crd)
    const noise = /\b(termurah|murah|redeem|code|link|links|accounts?|account|v\d+|basic|fw|nw|trial|invite|invitations?|devices?|promo|full|term|warentry|warranty|only|team)\b/gi;
    s = s.replace(noise, ' ');

    // Normalize 1200 credits / 1200crd variations
    s = s.replace(/\b(\d+)\s*(credits?|crd|cr)\b/gi, '$1crd');

    // Remove duration tokens from title
    const durPatterns = /\b\d+\s*(years?|tahun|thn|months?|bulan|bln|days?|hari|yr|yrs|m|y|d)\b|\d+(month|months|m|yr|yrs|year|years|day|days|d|bulan|thn)\b/gi;
    s = s.replace(durPatterns, ' ');

    // Remove non-alphanumeric and extra spaces
    s = s.replace(/[^a-z0-9\s]/g, ' ');
    return s.split(/\s+/).filter(Boolean).join(' ');
}

function extractCompareDuration(name, duration) {
    const cleanText = `${(name || '').replace(/<[^>]+>/g, ' ')} ${duration || ''}`.toLowerCase();
    const text = cleanText.replace(/\b\d+\s*(k|m|b|billion)?\s*(tokens?|credits?|crd|cr|gb|invitations?|invite|users?)\b/gi, ' ');

    // Lifetime
    if (/\b(lifetime|selamanya|permanen)\b/i.test(text)) {
        return 'lifetime';
    }

    // Years -> convert to months (e.g. 1 year -> 12m, 2 yr -> 24m)
    const mYr = text.match(/\b(\d+)\s*(years?|tahun|thn|yr|yrs|y)\b/i);
    if (mYr) {
        return `${parseInt(mYr[1], 10) * 12}m`;
    }

    // Months
    const mMo = text.match(/\b(\d+)\s*(months?|bulan|bln|mos?|m)\b/i);
    if (mMo) {
        return `${mMo[1]}m`;
    }

    // Days
    const mDa = text.match(/\b(\d+)\s*(days?|hari|day|d)\b/i);
    if (mDa) {
        return `${mDa[1]}d`;
    }

    return (duration || 'unknown').trim().toLowerCase();
}

function getProductCompareSignature(p) {
    const brand = cleanCompareBrandName(p.name);
    const dur = extractCompareDuration(p.name, p.duration);
    return `${brand}|${dur}`;
}

function getMultiSupplierDuplicateGroups() {
    const groupMap = new Map();

    (currentProducts || []).forEach(p => {
        const sig = getProductCompareSignature(p);
        if (!groupMap.has(sig)) {
            groupMap.set(sig, []);
        }
        groupMap.get(sig).push(p);
    });

    const groups = [];
    groupMap.forEach((items, sig) => {
        const sups = new Set(items.map(i => i.supplier_id));
        if (items.length > 1) {
            items.sort((a, b) => ((a.stock > 0 ? 0 : 1) - (b.stock > 0 ? 0 : 1)) || (a.supplier_price - b.supplier_price));
            
            const cheapest = items[0];
            const highest = items[items.length - 1];
            const rate = currentUsdRate || 16300;
            const savingsUsd = Math.max(0, highest.supplier_price - cheapest.supplier_price);
            const savingsIdr = Math.ceil(savingsUsd * rate / 1000.0) * 1000;
            const activeCount = items.filter(i => Boolean(i.enabled)).length;
            const isConflict = activeCount > 1;
            const isOptimized = activeCount === 1 && Boolean(cheapest.enabled);

            const parts = sig.split('|');
            const displayBrand = parts[0].split(' ').map(w => w.charAt(0).toUpperCase() + w.slice(1)).join(' ');
            let displayDur = parts[1] || '';
            if (displayDur.endsWith('m')) displayDur = `${displayDur.replace('m', '')} Bulan`;
            else if (displayDur.endsWith('d')) displayDur = `${displayDur.replace('d', '')} Hari`;

            groups.push({
                signature: sig,
                displayTitle: displayBrand,
                displayDuration: displayDur,
                emoji: cheapest.emoji || '📦',
                category: cheapest.category || 'General',
                items: items,
                cheapestProduct: cheapest,
                highestPrice: highest.supplier_price,
                savingsUsd: savingsUsd,
                savingsIdr: savingsIdr,
                activeCount: activeCount,
                isConflict: isConflict,
                isOptimized: isOptimized,
                uniqueSuppliers: Array.from(sups),
            });
        }
    });

    groups.sort((a, b) => {
        if (a.isConflict !== b.isConflict) return a.isConflict ? -1 : 1;
        return b.savingsUsd - a.savingsUsd;
    });

    return groups;
}

function updateCompareCounters() {
    const groups = getMultiSupplierDuplicateGroups();
    const btnBadge = document.getElementById('compare-btn-badge');
    const pillCount = document.getElementById('compare-pill-count');

    let totalItems = 0;
    groups.forEach(g => { totalItems += g.items.length; });

    if (btnBadge) btnBadge.textContent = String(groups.length);
    if (pillCount) pillCount.textContent = String(totalItems);
}

function openSupplierCompareModal(targetSignature = null) {
    if (targetSignature) {
        currentCompareSearchQuery = targetSignature.split('|')[0] || '';
        const searchInput = document.getElementById('cmp-search-input');
        if (searchInput) searchInput.value = currentCompareSearchQuery;
    }
    renderCompareModal();
    openModal('modal-supplier-compare');
}

function closeSupplierCompareModal() {
    closeModal('modal-supplier-compare');
}

function filterCompareModal() {
    const searchInput = document.getElementById('cmp-search-input');
    currentCompareSearchQuery = searchInput ? searchInput.value.trim().toLowerCase() : '';

    const selectedRadio = document.querySelector('input[name="cmp-filter-view"]:checked');
    currentCompareFilterView = selectedRadio ? selectedRadio.value : 'all';

    renderCompareModal();
}

function renderCompareModal() {
    const groups = getMultiSupplierDuplicateGroups();
    const rate = currentUsdRate || 16300;

    // Update global metrics chips
    const statGroupsEl = document.getElementById('cmp-stat-groups');
    const statVariantsEl = document.getElementById('cmp-stat-variants');
    const statSavingsEl = document.getElementById('cmp-stat-savings');
    const statActiveEl = document.getElementById('cmp-stat-active');

    let totalVariants = 0;
    let totalSavingsIdr = 0;
    let totalActive = 0;

    groups.forEach(g => {
        totalVariants += g.items.length;
        totalSavingsIdr += g.savingsIdr;
        totalActive += g.activeCount;
    });

    if (statGroupsEl) statGroupsEl.textContent = `${groups.length} Grup`;
    if (statVariantsEl) statVariantsEl.textContent = `${totalVariants} Varian`;
    if (statSavingsEl) statSavingsEl.textContent = `Rp ${totalSavingsIdr.toLocaleString('id-ID')}`;
    if (statActiveEl) statActiveEl.textContent = `${totalActive} Aktif`;

    // Filter displayed groups
    let displayedGroups = groups;
    if (currentCompareSearchQuery) {
        const q = currentCompareSearchQuery;
        displayedGroups = displayedGroups.filter(g => 
            g.displayTitle.toLowerCase().includes(q) ||
            g.displayDuration.toLowerCase().includes(q) ||
            g.items.some(i => i.name.toLowerCase().includes(q) || i.supplier_id.toLowerCase().includes(q))
        );
    }

    if (currentCompareFilterView === 'has_conflict') {
        displayedGroups = displayedGroups.filter(g => g.isConflict);
    } else if (currentCompareFilterView === 'optimized') {
        displayedGroups = displayedGroups.filter(g => g.isOptimized);
    }

    const container = document.getElementById('compare-modal-body');
    if (!container) return;

    if (displayedGroups.length === 0) {
        container.innerHTML = `
        <div style="text-align: center; padding: 36px 16px; background: var(--aurora-surface-subtle); border-radius: 12px; border: 1px dashed var(--aurora-border-strong);">
            <div style="font-size: 32px; margin-bottom: 8px;">🎉</div>
            <div style="font-size: 14px; font-weight: 700; color: var(--aurora-text);">Tidak ada grup yang cocok dengan filter.</div>
            <div style="font-size: 12px; color: var(--text-muted); margin-top: 4px;">Semua produk multi-supplier sudah rapi atau tidak ada hasil pencarian.</div>
        </div>`;
        return;
    }

    container.innerHTML = displayedGroups.map(group => {
        const cheapestId = group.cheapestProduct.id;
        const cheapestPrice = group.cheapestProduct.supplier_price;

        const conflictBadge = group.isConflict
            ? `<span class="badge" style="background: rgba(245, 158, 11, 0.18); color: #fbbf24; border: 1px solid rgba(245, 158, 11, 0.4); font-size: 11px; font-weight: 700;">⚠️ ${group.activeCount} Supplier Aktif (Bentrok di Toko)</span>`
            : group.isOptimized
            ? `<span class="badge" style="background: rgba(16, 185, 129, 0.18); color: #34d399; border: 1px solid rgba(16, 185, 129, 0.4); font-size: 11px; font-weight: 700;">✅ Teroptimasi (1 Supplier Termurah Aktif)</span>`
            : `<span class="badge" style="background: rgba(148, 163, 184, 0.15); color: #94a3b8; border: 1px solid rgba(148, 163, 184, 0.3); font-size: 11px; font-weight: 600;">⚪ Semua Nonaktif (${group.activeCount} aktif)</span>`;

        const savingsBadge = group.savingsUsd > 0
            ? `<span style="font-size: 11px; color: #34d399; font-weight: 700; background: rgba(16, 185, 129, 0.12); padding: 2px 8px; border-radius: 4px; border: 1px solid rgba(52, 211, 153, 0.3);">💰 Selisih HPP: $${group.savingsUsd.toFixed(2)} (Rp ${group.savingsIdr.toLocaleString('id-ID')})/item</span>`
            : '';

        const rowsHtml = group.items.map(p => {
            const isCheapest = p.id === cheapestId;
            const diffUsd = p.supplier_price - cheapestPrice;
            const diffIdr = Math.ceil(diffUsd * rate / 1000.0) * 1000;

            const supBadge = p.supplier_id === 'prime_digital'
                ? '<span class="badge" style="background: rgba(168,85,247,0.18); color: #c084fc; border: 1px solid rgba(168,85,247,0.35); font-weight: 700;">💎 Prime Digital</span>'
                : p.supplier_id === 'digitalcore'
                ? '<span class="badge" style="background: rgba(59,130,246,0.18); color: #60a5fa; border: 1px solid rgba(59,130,246,0.35); font-weight: 700;">⚡ DigitalCore</span>'
                : p.supplier_id === 'blaze_ott'
                ? '<span class="badge" style="background: rgba(249,115,22,0.18); color: #fb923c; border: 1px solid rgba(249,115,22,0.35); font-weight: 700;">🔥 Blaze OTT</span>'
                : p.supplier_id === 'nexvora'
                ? '<span class="badge" style="background: rgba(16,185,129,0.18); color: #34d399; border: 1px solid rgba(16,185,129,0.35); font-weight: 700;">🌐 Nexvora</span>'
                : p.supplier_id === 'nanolaroma'
                ? '<span class="badge" style="background: rgba(236,72,153,0.18); color: #f472b6; border: 1px solid rgba(236,72,153,0.35); font-weight: 700;">🌸 Nanolaroma</span>'
                : `<span class="badge" style="background: var(--bg-hover); color: var(--text-secondary);">${p.supplier_id}</span>`;

            const stockBadge = p.stock > 5
                ? `<span class="badge" style="background: rgba(16, 185, 129, 0.15); color: #34d399; font-size: 10.5px;">🟢 ${p.stock} Ready</span>`
                : p.stock > 0
                ? `<span class="badge" style="background: rgba(245, 158, 11, 0.15); color: #fbbf24; font-size: 10.5px;">🟡 ${p.stock} Menipis</span>`
                : `<span class="badge" style="background: rgba(244, 63, 94, 0.15); color: #fb7185; font-size: 10.5px;">🔴 0 Habis</span>`;

            const costIdr = p.cost_idr || (Math.ceil(p.supplier_price * rate / 1000.0) * 1000);
            const priceIdr = p.price_idr || (Math.ceil(p.our_price * rate / 1000.0) * 1000);
            const costIdrFormatted = 'Rp ' + costIdr.toLocaleString('id-ID');
            const priceIdrFormatted = 'Rp ' + priceIdr.toLocaleString('id-ID');

            const diffBadge = isCheapest
                ? `<span class="cmp-badge-cheapest">⭐ MODAL TERMURAH</span>`
                : `<span class="cmp-badge-higher">+$${diffUsd.toFixed(2)} (+Rp ${diffIdr.toLocaleString('id-ID')})</span>`;

            const pickBtn = isCheapest && p.enabled && group.activeCount === 1
                ? `<button class="btn btn-sm" disabled style="background: rgba(16, 185, 129, 0.2); color: #34d399; border: 1px solid rgba(52, 211, 153, 0.4); font-size: 11px; font-weight: 700; cursor: default;">✅ Aktif Terpilih</button>`
                : `<button class="btn btn-sm cmp-btn-pick-cheapest" onclick="chooseOnlyThisSupplier('${group.signature}', ${p.id})" title="Aktifkan varian supplier ini & nonaktifkan supplier lain di grup ini">
                    ${isCheapest ? '👑 Pilih Termurah Ini' : '👉 Pilih Supplier Ini Saja'}
                   </button>`;

            return `
            <tr class="${isCheapest ? 'cmp-row-cheapest' : ''}">
                <td>
                    <div style="display: flex; flex-direction: column; gap: 4px;">
                        <div>${supBadge}</div>
                        <span style="font-size: 10.5px; color: var(--text-muted);">ID: #${p.id}</span>
                    </div>
                </td>
                <td>
                    <div style="font-weight: 700; font-size: 13px; color: var(--aurora-text);">${p.name}</div>
                    <div style="font-size: 11px; color: #94a3b8; margin-top: 2px;">Durasi Supplier: <b>${p.duration || '-'}</b></div>
                </td>
                <td>
                    <div style="font-weight: 800; font-size: 13.5px; color: ${isCheapest ? '#34d399' : '#cbd5e1'};">
                        $${p.supplier_price.toFixed(2)} USD
                    </div>
                    <div style="font-size: 11px; color: var(--text-muted);">${costIdrFormatted}</div>
                    <div style="margin-top: 4px;">${diffBadge}</div>
                </td>
                <td>
                    <div style="font-weight: 800; font-size: 13.5px; color: #22d3ee;">${priceIdrFormatted}</div>
                    <div style="font-size: 10.5px; color: var(--text-muted);">$${p.our_price.toFixed(2)} USD</div>
                    <div style="font-size: 11px; color: #a78bfa; font-weight: 600; margin-top: 2px;">${p.margin ? p.margin.toFixed(0) : '50'}% Margin</div>
                </td>
                <td>
                    <div>${stockBadge}</div>
                </td>
                <td>
                    <div style="display: flex; flex-direction: column; gap: 6px; align-items: flex-start;">
                        <label class="switch" title="Aktifkan atau matikan varian ini secara independen">
                            <input type="checkbox" ${p.enabled ? 'checked' : ''} onchange="toggleCompareProductStatus(${p.id}, this.checked)">
                            <span class="slider"></span>
                        </label>
                        <span class="cmp-active-pill ${p.enabled ? 'on' : 'off'}">${p.enabled ? '🟢 Tampil' : '⚪ Sembunyi'}</span>
                    </div>
                </td>
                <td>
                    ${pickBtn}
                </td>
            </tr>`;
        }).join('');

        return `
        <div class="cmp-group-card ${group.isConflict ? 'has-conflict' : group.isOptimized ? 'is-optimized' : ''}">
            <div class="cmp-group-header">
                <div class="cmp-group-title-wrap">
                    <span class="cmp-group-emoji">${group.emoji}</span>
                    <div>
                        <div class="cmp-group-title">${group.displayTitle} (${group.displayDuration})</div>
                        <div class="cmp-group-tags" style="margin-top: 4px;">
                            ${conflictBadge}
                            ${savingsBadge}
                            <span class="badge" style="background: var(--aurora-surface-subtle); font-size: 10.5px; color: var(--aurora-text-muted);">${group.items.length} Opsi Supplier</span>
                        </div>
                    </div>
                </div>
                <div class="cmp-group-actions-quick">
                    <button type="button" class="btn btn-sm btn-accent cmp-btn-pick-cheapest" onclick="chooseOnlyThisSupplier('${group.signature}', ${cheapestId})" title="Aktifkan supplier termurah ($${cheapestPrice.toFixed(2)}) dan matikan duplikat supplier lain">
                        ⚡ Pilih Modal Termurah (${group.cheapestProduct.supplier_id === 'digitalcore' ? 'DigitalCore' : 'Prime'})
                    </button>
                </div>
            </div>

            <div class="cmp-table-container">
                <table class="cmp-table">
                    <thead>
                        <tr>
                            <th style="width: 130px;">Mitra Supplier</th>
                            <th>Nama & Durasi Asli</th>
                            <th style="width: 140px;">Modal HPP</th>
                            <th style="width: 130px;">Harga Jual Toko</th>
                            <th style="width: 100px;">Stok</th>
                            <th style="width: 110px;">Status Toko</th>
                            <th style="width: 150px;">Aksi Cepat</th>
                        </tr>
                    </thead>
                    <tbody>
                        ${rowsHtml}
                    </tbody>
                </table>
            </div>
        </div>`;
    }).join('');
}

async function toggleCompareProductStatus(productId, isChecked) {
    await adjustProduct(productId, { enabled: isChecked });
    renderCompareModal();
    updateCompareCounters();
}

async function chooseOnlyThisSupplier(signature, chosenProductId) {
    const groups = getMultiSupplierDuplicateGroups();
    const group = groups.find(g => g.signature === signature);
    if (!group) return;

    const chosen = group.items.find(i => i.id === chosenProductId);
    const chosenName = chosen ? chosen.name : `#${chosenProductId}`;

    showToast(`⏳ Mengarahkan produk ke supplier pilihan (${chosen ? chosen.supplier_id : ''})...`);

    // Turn ON chosen product if not on
    if (!chosen.enabled) {
        await adjustProduct(chosenProductId, { enabled: true });
    }

    // Turn OFF all other products in this group
    for (const item of group.items) {
        if (item.id !== chosenProductId && item.enabled) {
            await adjustProduct(item.id, { enabled: false });
        }
    }

    renderCompareModal();
    renderProductsTable();
    updateCompareCounters();

    showToast(`🎉 Berhasil! Produk "${chosenName}" aktif sebagai supplier utama. Supplier lain dinonaktifkan.`, 'success');
}

async function applyBulkCheapestSupplier() {
    const groups = getMultiSupplierDuplicateGroups();
    if (groups.length === 0) {
        showToast('ℹ️ Tidak ada grup produk multi-supplier yang terdeteksi.');
        return;
    }

    const confirmMsg = `PILIH OTOMATIS SUPPLIER TERMURAH:\n\nSistem akan mengaktifkan supplier dengan MODAL HPP TERMURAH untuk semua ${groups.length} grup produk duplikat, dan menonaktifkan duplikat supplier yang lebih mahal.\n\nLanjutkan optimasi?`;
    if (!confirm(confirmMsg)) return;

    showToast(`⚡ Memulai optimasi modal untuk ${groups.length} grup produk...`);

    let updatedCount = 0;
    for (const group of groups) {
        const cheapest = group.cheapestProduct;

        // Activate cheapest
        if (!cheapest.enabled) {
            await adjustProduct(cheapest.id, { enabled: true });
            updatedCount++;
        }

        // Deactivate others
        for (const item of group.items) {
            if (item.id !== cheapest.id && item.enabled) {
                await adjustProduct(item.id, { enabled: false });
                updatedCount++;
            }
        }
    }

    renderCompareModal();
    renderProductsTable();
    updateCompareCounters();

    showToast(`🎉 Selesai! Seluruh ${groups.length} grup produk berhasil dioptimalkan ke supplier termurah!`, 'success');
}

function onSupplierFilterChange(supplierId) {
    currentSupplierFilter = supplierId;
    renderProductsTable();
}

function toggleMultiSupplierFilter(btn) {
    isMultiSupplierOnlyFilter = !isMultiSupplierOnlyFilter;
    if (isMultiSupplierOnlyFilter) {
        currentCategoryFilter = 'all';
        document.querySelectorAll('#category-pills .pill-btn').forEach(b => b.classList.remove('active'));
        if (btn) btn.classList.add('active');
    } else {
        if (btn) btn.classList.remove('active');
        const allBtn = document.querySelector('#category-pills .pill-btn:first-child');
        if (allBtn) allBtn.classList.add('active');
    }
    renderProductsTable();
}

function renderProductsTable() {

    // Update catalog header operational quick stats
    const elCatTot = document.getElementById('stat-cat-total');
    const elCatRdy = document.getElementById('stat-cat-ready');
    const elCatBadge = document.getElementById('badge-catalog-summary');
    if (currentProducts && Array.isArray(currentProducts)) {
        const totalProds = currentProducts.length;
        const readyProds = currentProducts.filter(p => p.enabled && p.stock > 0).length;
        if (elCatTot) elCatTot.textContent = totalProds;
        if (elCatRdy) elCatRdy.textContent = readyProds;
        if (elCatBadge) elCatBadge.textContent = `${readyProds} Produk Aktif Ready`;
    }

    const tbody = document.getElementById('products-table');
    if (!tbody) return;

    // Build multi-supplier duplicate mapping
    const duplicateGroups = getMultiSupplierDuplicateGroups();
    const duplicateMapByProdId = new Map();
    const duplicateProductIds = new Set();

    duplicateGroups.forEach(g => {
        g.items.forEach(item => {
            duplicateProductIds.add(item.id);
            duplicateMapByProdId.set(item.id, {
                signature: g.signature,
                count: g.items.length,
                isCheapest: item.id === g.cheapestProduct.id,
                cheapestPrice: g.cheapestProduct.supplier_price,
            });
        });
    });

    let filtered = currentProducts;

    // Filter by Multi-Supplier Duplicates Only
    if (isMultiSupplierOnlyFilter) {
        filtered = filtered.filter(p => duplicateProductIds.has(p.id));
    }

    // Filter by Supplier
    if (currentSupplierFilter !== 'all') {
        filtered = filtered.filter(p => p.supplier_id === currentSupplierFilter);
    }

    // Filter by Category
    if (currentCategoryFilter !== 'all') {
        filtered = filtered.filter(p => p.category === currentCategoryFilter);
    }

    // Filter by Search Query
    if (currentSearchQuery.trim()) {
        const q = currentSearchQuery.toLowerCase();
        filtered = filtered.filter(p => 
            p.name.toLowerCase().includes(q) || 
            (p.duration && p.duration.toLowerCase().includes(q)) ||
            (p.category && p.category.toLowerCase().includes(q))
        );
    }

    if (filtered.length === 0) {
        tbody.innerHTML = '<tr><td colspan="8" style="text-align: center; padding: 24px; color: var(--text-muted);">Tidak ada produk yang cocok dengan pencarian.</td></tr>';
        const mobileList = document.getElementById('products-mobile-list');
        if (mobileList) {
            mobileList.innerHTML = '<div style="text-align: center; padding: 24px; color: var(--text-muted); background: var(--bg-card); border-radius: 12px;">Tidak ada produk yang cocok dengan pencarian.</div>';
        }
        updateProductViewModeUI();
        updateCompareCounters();
        return;
    }

    tbody.innerHTML = filtered.map(p => {
        const supplierBadge = p.supplier_id === 'prime_digital'
            ? '<span class="badge badge-accent" style="font-weight: 600;">💎 Prime</span>'
            : p.supplier_id === 'digitalcore'
            ? '<span class="badge" style="background: rgba(56, 189, 248, 0.14); color: #38bdf8; border: 1px solid rgba(56, 189, 248, 0.34); font-weight: 600;">⚡ DC</span>'
            : p.supplier_id === 'blaze_ott'
            ? '<span class="badge" style="background: rgba(249, 115, 22, 0.14); color: #fb923c; border: 1px solid rgba(249, 115, 22, 0.34); font-weight: 600;">🔥 Blaze</span>'
            : p.supplier_id === 'nexvora'
            ? '<span class="badge" style="background: rgba(16, 185, 129, 0.14); color: #34d399; border: 1px solid rgba(16, 185, 129, 0.34); font-weight: 600;">🌐 Nexvora</span>'
            : p.supplier_id === 'nanolaroma'
            ? '<span class="badge" style="background: rgba(236, 72, 153, 0.14); color: #f472b6; border: 1px solid rgba(236, 72, 153, 0.34); font-weight: 600;">🌸 Nanolaroma</span>'
            : `<span class="badge" style="background: var(--aurora-surface-subtle); color: var(--aurora-text-muted);">${p.supplier_id}</span>`;

        const hasDesc = p.description && p.description.trim().length > 0;
        const descBtn = hasDesc
            ? ''
            : `<button class="desc-badge-empty" onclick="openProductEditModal(${p.id})" title="Belum ada deskripsi khusus. Klik untuk menulis">+ Deskripsi</button>`;

        const stockBadge = p.stock > 5
            ? `<span class="badge" style="background: rgba(16, 185, 129, 0.15); color: #34d399; font-size: 10px;">🟢 Ready</span>`
            : p.stock > 0
            ? `<span class="badge" style="background: rgba(245, 158, 11, 0.15); color: #fbbf24; font-size: 10px;">🟡 Menipis</span>`
            : `<span class="badge" style="background: rgba(244, 63, 94, 0.15); color: #fb7185; font-size: 10px;">🔴 Habis</span>`;

        const rate = p.usd_rate || currentUsdRate || 16300;
        const costIdr = p.cost_idr || (Math.ceil(p.supplier_price * rate / 1000.0) * 1000);
        const priceIdr = p.price_idr || (Math.ceil(p.our_price * rate / 1000.0) * 1000);
        const profitIdr = Math.max(0, priceIdr - costIdr);
        const costIdrFormatted = 'Rp ' + costIdr.toLocaleString('id-ID');
        const priceIdrFormatted = 'Rp ' + priceIdr.toLocaleString('id-ID');
        const profitIdrFormatted = 'Rp ' + profitIdr.toLocaleString('id-ID');

        const dupInfo = duplicateMapByProdId.get(p.id);
        const dupBadge = dupInfo
            ? `<span class="badge-cmp-duplicate" onclick="openSupplierCompareModal('${dupInfo.signature}')" title="Ada ${dupInfo.count} varian supplier untuk produk ini. Klik untuk bandingkan!">⚖️ Multi-Supplier (${dupInfo.count})</span>` +
              (dupInfo.isCheapest ? ` <span class="badge-cmp-cheapest-item" title="Modal supplier paling murah dalam kelompoknya">⭐ Termurah ($${p.supplier_price.toFixed(2)})</span>` : '')
            : '';

        return `
        <tr id="prod-row-${p.id}">
            <td>
                <div style="display: flex; align-items: flex-start; gap: 12px; min-width: 250px;">
                    <span style="font-size: 24px; line-height: 1; flex-shrink: 0; width: 40px; height: 40px; display: inline-flex; align-items: center; justify-content: center; background: var(--aurora-surface-subtle); border: 1px solid var(--aurora-border); border-radius: 10px;">${p.emoji || '📦'}</span>
                    <div style="min-width: 0; flex: 1;">
                        <div style="font-weight: 800; font-size: 14.5px; color: var(--aurora-text); line-height: 1.4; white-space: normal; word-break: break-word; cursor: pointer;" onclick="openProductEditModal(${p.id})" title="Klik untuk edit">${p.name}</div>
                        <div style="display: flex; gap: 6px; align-items: center; margin-top: 6px; flex-wrap: wrap;">
                            <span style="font-size: 11px; color: var(--aurora-text-muted); background: var(--aurora-surface-subtle); border: 1px solid var(--aurora-border); padding: 2px 7px; border-radius: 4px; font-weight: 600;">⏱️ ${p.duration || '-'}</span>
                            ${dupBadge}
                            ${descBtn}
                        </div>
                    </div>
                </div>
            </td>
            <td>
                <div style="display: flex; flex-direction: column; gap: 4px;">
                    <div>${supplierBadge}</div>
                    <span style="font-size: 11px; color: var(--accent-blue);">${p.category}</span>
                </div>
            </td>
            <td>
                <div style="font-weight: 600; font-size: 13px;">${costIdrFormatted}</div>
                <div style="font-size: 10.5px; color: var(--text-muted);">$${p.supplier_price.toFixed(2)} USD</div>
            </td>
            <td>
                <div style="display: flex; flex-direction: column; gap: 4px; min-width: 145px;">
                    <div style="cursor: pointer; display: inline-flex; align-items: center; gap: 4px;"
                         onclick="quickSetIdrPrice(${p.id})"
                         title="Klik untuk langsung set harga dalam Rupiah (contoh: 125000 atau 125k)">
                        <span style="font-weight: 800; font-size: 14px; color: #22d3ee;" id="price-idr-label-${p.id}">${priceIdrFormatted}</span>
                        <span style="font-size: 10px; opacity: 0.6; color: #22d3ee;" title="Ubah Rupiah">✏️</span>
                    </div>
                    <div class="stepper-container" id="stepper-price-wrap-${p.id}">
                        <button type="button" class="stepper-btn neg stepper-price-btn-${p.id}" onclick="adjustProduct(${p.id}, {price_delta: -0.50})" title="Kurang -$0.50">-0.5</button>
                        <span class="stepper-currency">$</span>
                        <input type="text" inputmode="decimal" class="stepper-input" value="${p.our_price.toFixed(2)}"
                                data-orig-val="${p.our_price.toFixed(2)}"
                                id="price-input-${p.id}"
                                onfocus="this.dataset.origVal = this.value"
                                onkeydown="if(event.key==='Enter'){this.blur();}"
                                onchange="onPriceInputChange(${p.id}, this)">
                        <button type="button" class="stepper-btn pos stepper-price-btn-${p.id}" onclick="adjustProduct(${p.id}, {price_delta: 0.50})" title="Tambah +$0.50">+0.5</button>
                    </div>
                </div>
            </td>
            <td>
                <div style="font-weight: 700; color: #34d399; font-size: 13px;" id="profit-idr-label-${p.id}">+${profitIdrFormatted}</div>
                <span class="${p.margin >= 45 ? 'text-green' : p.margin < 15 ? 'text-red' : 'text-orange'}" style="font-size: 11px; font-weight: 600;" id="margin-${p.id}">
                    ${p.margin.toFixed(0)}% Margin
                </span>
            </td>
            <td>
                <div style="display: flex; flex-direction: column; gap: 4px; min-width: 130px;">
                    <div class="stepper-container" id="stepper-stock-wrap-${p.id}">
                        <button type="button" class="stepper-btn neg stepper-stock-btn-${p.id}" onclick="adjustProduct(${p.id}, {stock_delta: -1})" title="Kurang -1 stok">-1</button>
                        <input type="text" inputmode="numeric" class="stepper-input" style="width: 54px;" value="${p.stock}"
                                data-orig-val="${p.stock}"
                                id="stock-input-${p.id}"
                                onfocus="this.dataset.origVal = this.value"
                                onkeydown="if(event.key==='Enter'){this.blur();}"
                                onchange="onStockInputChange(${p.id}, this)">
                        <button type="button" class="stepper-btn pos stepper-stock-btn-${p.id}" onclick="adjustProduct(${p.id}, {stock_delta: 5})" title="Tambah +5 stok">+5</button>
                    </div>
                    <div id="stock-badge-${p.id}">${stockBadge}</div>
                </div>
            </td>
            <td>
                <label class="switch" title="Aktifkan / Sembunyikan produk di Store">
                    <input type="checkbox" ${p.enabled ? 'checked' : ''} onchange="adjustProduct(${p.id}, {enabled: this.checked})">
                    <span class="slider"></span>
                </label>
            </td>
            <td>
                <div style="display: flex; gap: 6px; min-width: 156px;">
                    <button class="quick-btn btn-glass-preview" onclick="openDescPreviewModal(${p.id})" title="Lihat Pratinjau Tampilan Pembeli di Telegram">👁️ Preview</button>
                    <button class="quick-btn btn-glass-edit" onclick="openProductEditModal(${p.id})" title="Edit Detail & Deskripsi Khusus">📝 Edit</button>
                </div>
            </td>
        </tr>
        `;
    }).join('');

    // Also render clean Mobile Product Cards with full details & preview
    const mobileList = document.getElementById('products-mobile-list');
    if (mobileList) {
        mobileList.innerHTML = filtered.map(p => {
            const supplierBadge = p.supplier_id === 'prime_digital'
                ? '<span class="badge" style="background: rgba(168,85,247,0.18); color: #c084fc; border: 1px solid rgba(168,85,247,0.35); font-weight: 600; font-size: 10px; padding: 2px 6px; border-radius: 4px;">💎 Prime</span>'
                : p.supplier_id === 'digitalcore'
                ? '<span class="badge" style="background: rgba(59,130,246,0.18); color: #60a5fa; border: 1px solid rgba(59,130,246,0.35); font-weight: 600; font-size: 10px; padding: 2px 6px; border-radius: 4px;">⚡ DC</span>'
                : p.supplier_id === 'blaze_ott'
                ? '<span class="badge" style="background: rgba(249,115,22,0.18); color: #fb923c; border: 1px solid rgba(249,115,22,0.35); font-weight: 600; font-size: 10px; padding: 2px 6px; border-radius: 4px;">🔥 Blaze</span>'
                : p.supplier_id === 'nexvora'
                ? '<span class="badge" style="background: rgba(16,185,129,0.18); color: #34d399; border: 1px solid rgba(16,185,129,0.35); font-weight: 600; font-size: 10px; padding: 2px 6px; border-radius: 4px;">🌐 Nexvora</span>'
                : p.supplier_id === 'nanolaroma'
                ? '<span class="badge" style="background: rgba(236,72,153,0.18); color: #f472b6; border: 1px solid rgba(236,72,153,0.35); font-weight: 600; font-size: 10px; padding: 2px 6px; border-radius: 4px;">🌸 Nanolaroma</span>'
                : `<span class="badge" style="background: var(--bg-hover); color: var(--text-secondary); font-size: 10px; padding: 2px 6px; border-radius: 4px;">${p.supplier_id}</span>`;

            const stockBadge = p.stock > 5
                ? `<span class="badge" style="background: rgba(16, 185, 129, 0.15); color: #34d399; font-size: 10px; padding: 2px 6px; border-radius: 4px;">🟢 ${p.stock}</span>`
                : p.stock > 0
                ? `<span class="badge" style="background: rgba(245, 158, 11, 0.15); color: #fbbf24; font-size: 10px; padding: 2px 6px; border-radius: 4px;">🟡 ${p.stock}</span>`
                : `<span class="badge" style="background: rgba(244, 63, 94, 0.15); color: #fb7185; font-size: 10px; padding: 2px 6px; border-radius: 4px;">🔴 Habis</span>`;

            const rate = p.usd_rate || currentUsdRate || 16300;
            const costIdr = p.cost_idr || (Math.ceil(p.supplier_price * rate / 1000.0) * 1000);
            const priceIdr = p.price_idr || (Math.ceil(p.our_price * rate / 1000.0) * 1000);
            const profitIdr = Math.max(0, priceIdr - costIdr);
            const costIdrFormatted = 'Rp ' + costIdr.toLocaleString('id-ID');
            const priceIdrFormatted = 'Rp ' + priceIdr.toLocaleString('id-ID');
            const profitIdrFormatted = 'Rp ' + profitIdr.toLocaleString('id-ID');

            const dupInfo = duplicateMapByProdId.get(p.id);
            const dupBadge = dupInfo
                ? `<span class="badge-cmp-duplicate" onclick="openSupplierCompareModal('${dupInfo.signature}')" title="Ada ${dupInfo.count} varian supplier untuk produk ini. Klik untuk bandingkan!">⚖️ Multi-Supplier (${dupInfo.count})</span>` +
                  (dupInfo.isCheapest ? ` <span class="badge-cmp-cheapest-item" title="Modal supplier paling murah dalam kelompoknya">⭐ Termurah ($${p.supplier_price.toFixed(2)})</span>` : '')
                : '';

            return `
            <div class="prod-card-item" id="mob-line-${p.id}">
                <!-- Header: Emoji, Full Title, Badges & Switch -->
                <div class="prod-card-header">
                    <div class="prod-card-header-left">
                        <span class="prod-card-emoji">${p.emoji || '📦'}</span>
                        <div class="prod-card-title-wrap">
                            <div class="prod-card-name" onclick="openProductEditModal(${p.id})" title="Klik untuk edit">${p.name}</div>
                            <div class="prod-card-badges-row">
                                ${p.duration ? `<span class="prod-card-duration">⏱️ ${p.duration}</span>` : ''}
                                ${dupBadge}
                                ${supplierBadge}
                                ${stockBadge}
                                <span class="prod-card-cat">${p.category || 'General'}</span>
                            </div>
                        </div>
                    </div>
                    <div class="prod-card-header-right">
                        <div class="prod-card-switch-wrap">
                            <label class="switch prod-card-switch" title="Aktifkan / Sembunyikan produk di Store">
                                <input type="checkbox" ${p.enabled ? 'checked' : ''} onchange="adjustProduct(${p.id}, {enabled: this.checked})">
                                <span class="slider"></span>
                            </label>
                            <span class="prod-card-switch-text ${p.enabled ? 'text-green' : 'text-muted'}">${p.enabled ? 'Aktif' : 'Off'}</span>
                        </div>
                    </div>
                </div>

                <!-- Pricing & Margin Micro-Grid -->
                <div class="prod-card-metrics">
                    <div class="prod-card-metric-col" onclick="openQuickPriceModal(${p.id})" title="Klik untuk ubah harga jual">
                        <span class="metric-col-label">HARGA JUAL</span>
                        <span class="metric-col-val price-val" id="mob-price-${p.id}">${priceIdrFormatted}</span>
                        <span class="metric-col-sub">$${p.our_price.toFixed(2)} USD ✏️</span>
                    </div>
                    <div class="prod-card-metric-col">
                        <span class="metric-col-label">MODAL (HPP)</span>
                        <span class="metric-col-val cost-val">${costIdrFormatted}</span>
                        <span class="metric-col-sub">$${p.supplier_price.toFixed(2)} USD</span>
                    </div>
                    <div class="prod-card-metric-col">
                        <span class="metric-col-label">PROFIT & MARGIN</span>
                        <span class="metric-col-val profit-val ${p.margin >= 45 ? 'text-green' : p.margin < 15 ? 'text-red' : 'text-orange'}" id="mob-profit-${p.id}">
                            +${profitIdrFormatted}
                        </span>
                        <span class="metric-col-sub ${p.margin >= 45 ? 'text-green' : p.margin < 15 ? 'text-red' : 'text-orange'}">
                            ${p.margin.toFixed(0)}% Margin
                        </span>
                    </div>
                </div>

                <!-- Action Bar: Review/Preview, Edit & Quick Price -->
                <div class="prod-card-actions">
                    <button type="button" class="prod-card-btn-preview" onclick="openDescPreviewModal(${p.id})" title="Lihat Pratinjau Deskripsi Pembeli Telegram">
                        👁️ Preview Deskripsi
                    </button>
                    <button type="button" class="prod-card-btn-edit" onclick="openProductEditModal(${p.id})" title="Edit Detail & Deskripsi Khusus">
                        📝 Edit Detail
                    </button>
                    <button type="button" class="prod-card-btn-price" onclick="openQuickPriceModal(${p.id})" title="Set Harga Cepat (IDR)">
                        💰 Set Harga
                    </button>
                </div>
            </div>
            `;
        }).join('');
    }
    updateProductViewModeUI();
    if (currentProductViewMode === 'canvas') {
        renderProductsCanvas();
    }
    updateCompareCounters();
}

// ── Product View Mode (Table Scroll Samping vs Cards) ───────────
let currentProductViewMode = localStorage.getItem('dropship_product_view_mode') || (window.innerWidth <= 768 ? 'cards' : 'table');

function setProductViewMode(mode) {
    currentProductViewMode = mode;
    localStorage.setItem('dropship_product_view_mode', mode);
    updateProductViewModeUI();
    if (mode === 'canvas') {
        renderProductsCanvas();
    }
}

function updateProductViewModeUI() {
    const tableContainer = document.getElementById('products-table-container');
    const mobileList = document.getElementById('products-mobile-list');
    const canvasContainer = document.getElementById('products-canvas-container');
    const btnTable = document.getElementById('btn-view-table');
    const btnCards = document.getElementById('btn-view-cards');
    const btnCanvas = document.getElementById('btn-view-canvas');
    const scrollHint = document.getElementById('table-scroll-hint');

    const isTable = currentProductViewMode === 'table';
    const isCards = currentProductViewMode === 'cards';
    const isCanvas = currentProductViewMode === 'canvas';

    if (tableContainer) tableContainer.style.display = isTable ? 'block' : 'none';
    if (mobileList) mobileList.style.display = isCards ? 'flex' : 'none';
    if (canvasContainer) canvasContainer.style.display = isCanvas ? 'block' : 'none';

    if (btnTable) btnTable.classList.toggle('active', isTable);
    if (btnCards) btnCards.classList.toggle('active', isCards);
    if (btnCanvas) btnCanvas.classList.toggle('active', isCanvas);
    if (scrollHint) scrollHint.style.display = isTable ? 'inline-flex' : 'none';
}

function filterProducts() {
    const input = document.getElementById('prod-search');
    const val = input ? input.value : '';
    currentSearchQuery = val;
    const globalInput = document.getElementById('global-search-input');
    if (globalInput && globalInput.value !== val) {
        globalInput.value = val;
        updateSearchKbd(val);
    }
    renderProductsTable();
}

function setCategoryFilter(category, btn) {
    currentCategoryFilter = category;
    isMultiSupplierOnlyFilter = false;
    const pillCmp = document.getElementById('pill-compare-filter');
    if (pillCmp) pillCmp.classList.remove('active');
    document.querySelectorAll('#category-pills .pill-btn').forEach(b => b.classList.remove('active'));
    if (btn) btn.classList.add('active');
    renderProductsTable();
}

const inFlightAdjustProducts = new Set();
let currentQpProduct = null;

function quickSetIdrPrice(id) {
    openQuickPriceModal(id);
}

function openQuickPriceModal(id) {
    const prod = currentProducts.find(p => p.id == id);
    if (!prod) return;
    currentQpProduct = prod;

    const rate = currentUsdRate || 16300;
    const currentPriceIdr = prod.price_idr_formatted || ('Rp ' + Math.ceil(prod.our_price * rate / 1000.0 * 1000).toLocaleString('id-ID'));
    const currentCostIdr = prod.cost_idr_formatted || ('Rp ' + Math.ceil(prod.supplier_price * rate / 1000.0 * 1000).toLocaleString('id-ID'));

    const prodIdInput = document.getElementById('qp-prod-id');
    const emojiEl = document.getElementById('qp-emoji');
    const titleEl = document.getElementById('qp-title');
    const supBadge = document.getElementById('qp-sup-badge');
    const durationEl = document.getElementById('qp-duration');
    const curPriceEl = document.getElementById('qp-current-price');
    const curUsdEl = document.getElementById('qp-current-usd');
    const costPriceEl = document.getElementById('qp-cost-price');
    const costUsdEl = document.getElementById('qp-cost-usd');
    const rateHintEl = document.getElementById('qp-usd-rate-hint');

    if (prodIdInput) prodIdInput.value = prod.id;
    if (emojiEl) emojiEl.textContent = prod.emoji || '📦';
    if (titleEl) titleEl.textContent = prod.name;
    if (supBadge) supBadge.textContent = prod.supplier_id === 'digitalcore' ? '🏢 DigitalCore' : '💎 Prime Digital';
    if (durationEl) durationEl.textContent = prod.duration ? `⏱️ ${prod.duration}` : '⏱️ 1 Bulan';

    if (curPriceEl) curPriceEl.textContent = currentPriceIdr;
    if (curUsdEl) curUsdEl.textContent = `$${prod.our_price.toFixed(2)}`;
    if (costPriceEl) costPriceEl.textContent = currentCostIdr;
    if (costUsdEl) costUsdEl.textContent = `$${prod.supplier_price.toFixed(2)}`;
    if (rateHintEl) rateHintEl.textContent = `Kurs: Rp ${Math.round(rate).toLocaleString('id-ID')}`;

    const input = document.getElementById('qp-input');
    if (input) {
        input.value = Math.round(prod.our_price * rate).toString();
    }
    onQuickPriceInputChange();

    openModal('modal-quick-price');
    setTimeout(() => {
        if (input) {
            input.focus();
            input.select();
        }
    }, 150);
}

function parseSmartPriceClient(valStr, usdRate) {
    if (!valStr) return null;
    let s = String(valStr).trim().toLowerCase();
    ['rp.', 'rp', 'idr', '$', 'usd'].forEach(p => { s = s.replace(p, ''); });
    s = s.trim();
    let multiplier = 1.0;
    if (s.endsWith('k')) {
        multiplier = 1000.0;
        s = s.slice(0, -1).trim();
    } else if (s.endsWith('rb')) {
        multiplier = 1000.0;
        s = s.slice(0, -2).trim();
    } else if (s.endsWith('jt')) {
        multiplier = 1000000.0;
        s = s.slice(0, -2).trim();
    }
    if (s.includes('.') && s.includes(',')) {
        if (s.indexOf('.') < s.indexOf(',')) {
            s = s.replace(/\./g, '').replace(',', '.');
        } else {
            s = s.replace(/,/g, '');
        }
    } else if (s.includes('.')) {
        const parts = s.split('.');
        if (parts.length > 1 && parts[parts.length - 1].length === 3 && multiplier === 1.0) {
            s = parts.join('');
        }
    } else if (s.includes(',')) {
        const parts = s.split(',');
        if (parts.length > 1 && parts[parts.length - 1].length === 3 && multiplier === 1.0) {
            s = parts.join('');
        } else {
            s = s.replace(',', '.');
        }
    }
    const num = parseFloat(s) * multiplier;
    if (isNaN(num) || num <= 0) return null;
    const rate = (usdRate && usdRate > 0) ? usdRate : 16300;
    if (num > 500) {
        return Math.max(0.01, Math.round(num / rate * 100) / 100);
    }
    return Math.max(0.01, Math.round(num * 100) / 100);
}

function onQuickPriceInputChange() {
    if (!currentQpProduct) return;
    const rate = currentUsdRate || 16300;
    const inputEl = document.getElementById('qp-input');
    const rawVal = inputEl ? inputEl.value : '';
    const usd = parseSmartPriceClient(rawVal, rate);

    const priceLabel = document.getElementById('qp-calc-price');
    const profitLabel = document.getElementById('qp-calc-profit');
    const submitBtn = document.getElementById('qp-btn-submit');

    if (usd === null || usd <= 0) {
        if (priceLabel) {
            priceLabel.textContent = 'Format belum valid';
            priceLabel.style.color = 'var(--text-muted)';
        }
        if (profitLabel) {
            profitLabel.textContent = '-';
            profitLabel.style.color = 'var(--text-muted)';
        }
        if (submitBtn) submitBtn.disabled = true;
        return;
    }

    if (submitBtn) submitBtn.disabled = false;
    const idr = Math.ceil(usd * rate / 1000.0) * 1000;
    const costIdr = Math.ceil(currentQpProduct.supplier_price * rate / 1000.0) * 1000;
    const profitIdr = idr - costIdr;
    const profitMargin = currentQpProduct.supplier_price > 0
        ? Math.round(((usd - currentQpProduct.supplier_price) / currentQpProduct.supplier_price) * 100)
        : 100;

    if (priceLabel) {
        priceLabel.textContent = `Rp ${idr.toLocaleString('id-ID')} ($${usd.toFixed(2)})`;
        priceLabel.style.color = '#22d3ee';
    }

    const profitSign = profitIdr >= 0 ? '+' : '';
    if (profitLabel) {
        profitLabel.textContent = `${profitSign}Rp ${profitIdr.toLocaleString('id-ID')} (${profitMargin}% margin)`;
        profitLabel.style.color = profitIdr >= 0 ? '#34d399' : '#fb7185';
    }
}

function applyQuickPriceDelta(deltaIdr) {
    if (!currentQpProduct) return;
    const rate = currentUsdRate || 16300;
    const inputEl = document.getElementById('qp-input');
    const curUsd = parseSmartPriceClient(inputEl ? inputEl.value : '', rate) || currentQpProduct.our_price;
    const curIdr = Math.round(curUsd * rate);
    const newIdr = Math.max(1000, curIdr + deltaIdr);
    if (inputEl) inputEl.value = newIdr.toString();
    onQuickPriceInputChange();
}

function applyQuickPriceMargin(pct) {
    if (!currentQpProduct) return;
    const rate = currentUsdRate || 16300;
    const costUsd = currentQpProduct.supplier_price || 0.5;
    const targetUsd = costUsd * (1 + (pct / 100));
    const targetIdr = Math.ceil(targetUsd * rate / 1000.0) * 1000;
    const inputEl = document.getElementById('qp-input');
    if (inputEl) inputEl.value = targetIdr.toString();
    onQuickPriceInputChange();
}

function applyQuickPrice50Margin() {
    applyQuickPriceMargin(50);
}

async function submitQuickPriceModal() {
    if (!currentQpProduct) return;
    const id = currentQpProduct.id;
    const inputEl = document.getElementById('qp-input');
    const rawVal = inputEl ? inputEl.value.trim() : '';
    if (!rawVal) {
        showToast('⚠️ Masukkan nominal harga yang valid', 'error');
        return;
    }

    const submitBtn = document.getElementById('qp-btn-submit');
    if (submitBtn) {
        submitBtn.disabled = true;
        submitBtn.textContent = '⏳ Menyimpan...';
    }

    try {
        await adjustProduct(id, { price: rawVal });
        closeModal('modal-quick-price');
        showToast(`✅ Harga #${id} (${currentQpProduct.name}) berhasil diperbarui!`);
    } catch (err) {
        showToast('❌ Gagal memperbarui harga', 'error');
    } finally {
        if (submitBtn) {
            submitBtn.disabled = false;
            submitBtn.textContent = '💾 Simpan Harga';
        }
    }
}


async function onPriceInputChange(id, el) {
    const val = (typeof el === 'object' && el !== null && el.value !== undefined) ? el.value.trim() : String(el).trim();
    const orig = (typeof el === 'object' && el !== null && el.dataset && el.dataset.origVal) ? el.dataset.origVal.trim() : null;
    if (orig !== null && val === orig) {
        return; // Nilai tidak berubah, hindari request ganda
    }
    if (!val) {
        showToast('⚠️ Masukkan nominal harga yang valid', 'error');
        if (typeof el === 'object' && el && orig) el.value = orig;
        return;
    }
    await adjustProduct(id, { price: val });
}

async function onStockInputChange(id, el) {
    const val = (typeof el === 'object' && el !== null && el.value !== undefined) ? el.value.trim() : String(el).trim();
    const orig = (typeof el === 'object' && el !== null && el.dataset && el.dataset.origVal) ? el.dataset.origVal.trim() : null;
    if (orig !== null && val === orig) {
        return;
    }
    const stock = parseInt(val, 10);
    if (isNaN(stock) || stock < 0) {
        showToast('⚠️ Masukkan jumlah stok yang valid (angka bulat >= 0)', 'error');
        if (typeof el === 'object' && el && orig) el.value = orig;
        return;
    }
    await adjustProduct(id, { stock: stock });
}

async function adjustProduct(id, params) {
    // Cegah race condition / klik ganda cepat
    if (inFlightAdjustProducts.has(id)) {
        return;
    }
    inFlightAdjustProducts.add(id);

    // Disable stepper buttons sementara untuk produk ini
    const btnList = document.querySelectorAll(`.stepper-price-btn-${id}, .stepper-stock-btn-${id}`);
    btnList.forEach(b => { b.disabled = true; b.style.opacity = '0.5'; });

    try {
        const res = await fetchAPI(`product/${id}/adjust`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(params),
        });

        if (res && res.success) {
            const prod = res.product;
            // Update local array (loose equality p.id == id)
            const idx = currentProducts.findIndex(p => p.id == id);
            if (idx !== -1) {
                currentProducts[idx] = { ...currentProducts[idx], ...prod };
            }

            // Update row fields
            const pInput = document.getElementById(`price-input-${id}`);
            const sInput = document.getElementById(`stock-input-${id}`);
            const mSpan = document.getElementById(`margin-${id}`);
            const pLabel = document.getElementById(`price-idr-label-${id}`);
            const profLabel = document.getElementById(`profit-idr-label-${id}`);
            const sBadge = document.getElementById(`stock-badge-${id}`);

            const priceIdrStr = prod.price_idr_formatted || ('Rp ' + (prod.price_idr ? prod.price_idr.toLocaleString('id-ID') : '0'));
            const profitIdrStr = prod.profit_idr_formatted || ('Rp ' + (prod.profit_idr ? prod.profit_idr.toLocaleString('id-ID') : '0'));

            if (pInput) {
                pInput.value = prod.our_price.toFixed(2);
                pInput.dataset.origVal = prod.our_price.toFixed(2);
            }
            if (sInput) {
                sInput.value = prod.stock;
                sInput.dataset.origVal = String(prod.stock);
            }
            if (pLabel) {
                pLabel.textContent = priceIdrStr;
                pLabel.style.transition = 'color 0.2s';
                pLabel.style.color = '#34d399';
                setTimeout(() => { if (pLabel) pLabel.style.color = '#22d3ee'; }, 600);
            }
            if (profLabel) {
                profLabel.textContent = `+${profitIdrStr}`;
            }
            if (mSpan) {
                mSpan.className = prod.margin >= 45 ? 'text-green' : prod.margin < 15 ? 'text-red' : 'text-orange';
                mSpan.innerHTML = `${prod.margin.toFixed(0)}% Margin`;
            }
            if (sBadge) {
                const stock = prod.stock;
                sBadge.innerHTML = stock > 5
                    ? `<span class="badge" style="background: rgba(16, 185, 129, 0.15); color: #34d399; font-size: 10px; padding: 1px 5px; border-radius: 4px;">🟢 ${stock}</span>`
                    : stock > 0
                    ? `<span class="badge" style="background: rgba(245, 158, 11, 0.15); color: #fbbf24; font-size: 10px; padding: 1px 5px; border-radius: 4px;">🟡 ${stock}</span>`
                    : `<span class="badge" style="background: rgba(244, 63, 94, 0.15); color: #fb7185; font-size: 10px; padding: 1px 5px; border-radius: 4px;">🔴 Habis</span>`;
            }

            // Also update mobile card elements
            const mobPLabel = document.getElementById(`mob-price-${id}`);
            const mobProfLabel = document.getElementById(`mob-profit-${id}`);
            const mobPInput = document.getElementById(`mob-price-input-${id}`);
            const mobSInput = document.getElementById(`mob-stock-input-${id}`);
            if (mobPInput) mobPInput.value = prod.our_price.toFixed(2);
            if (mobSInput) mobSInput.value = prod.stock;
            if (mobPLabel) mobPLabel.textContent = priceIdrStr;
            if (mobProfLabel) mobProfLabel.textContent = `+${profitIdrStr} (${prod.margin.toFixed(0)}%)`;

            if (params.enabled !== undefined) {
                showToast(prod.enabled ? `🟢 Produk #${id} (${prod.name}) aktif & tampil di Store!` : `⚪ Produk #${id} (${prod.name}) disembunyikan dari Store!`);
            } else if (params.stock !== undefined || params.stock_delta !== undefined) {
                showToast(`📦 Stok #${id} diperbarui: ${prod.stock} unit`);
            } else {
                showToast(`✅ Harga #${id} (${prod.name}): ${priceIdrStr} ($${prod.our_price.toFixed(2)})`);
            }
        } else {
            const errMsg = (res && res.error) ? res.error : 'Gagal memperbarui produk';
            showToast(`❌ ${errMsg}`, 'error');
            const pInput = document.getElementById(`price-input-${id}`);
            if (pInput && pInput.dataset.origVal) pInput.value = pInput.dataset.origVal;
            const sInput = document.getElementById(`stock-input-${id}`);
            if (sInput && sInput.dataset.origVal) sInput.value = sInput.dataset.origVal;
        }
    } catch (err) {
        console.error(`adjustProduct error for #${id}:`, err);
        showToast('❌ Terjadi kendala saat menghubungi server', 'error');
    } finally {
        inFlightAdjustProducts.delete(id);
        const btnListReset = document.querySelectorAll(`.stepper-price-btn-${id}, .stepper-stock-btn-${id}`);
        btnListReset.forEach(b => { b.disabled = false; b.style.opacity = '1'; });
    }
}

async function bulkAdjustPrice(percent) {
    if (!confirm(`Terapkan penyesuaian harga ${percent > 0 ? '+' : ''}${percent}% ke SEMUA produk yang tampil?`)) {
        return;
    }
    let updated = 0;
    for (const p of currentProducts) {
        await adjustProduct(p.id, { price_percent: percent });
        updated++;
    }
    showToast(`✅ ${updated} produk berhasil disesuaikan ${percent}%!`);
    loadProducts();
}

// ── Dedicated Product Description Quick Preview ───────────
let currentPreviewProdId = null;
let currentPreviewDescText = '';

async function openDescPreviewModal(id) {
    let p = currentProducts.find(item => item.id === id);
    if (!p || !p.description) {
        const detail = await fetchAPI(`product/${id}/detail`);
        if (detail) {
            p = { ...(p || {}), ...detail };
        }
    }
    if (!p) {
        showToast('❌ Gagal memuat data produk', 'error');
        return;
    }

    currentPreviewProdId = id;
    const rate = currentUsdRate || 16300;
    const priceIdr = Math.ceil(p.our_price * rate / 1000.0) * 1000;
    const idrFormatted = `Rp ${priceIdr.toLocaleString('id-ID')}`;

    document.getElementById('pv-emoji').textContent = p.emoji || '📦';
    document.getElementById('pv-name').textContent = p.name;
    document.getElementById('pv-cat-badge').textContent = p.category || 'AI Tools';
    const pvSupLabels = {
        prime_digital: '💎 Prime Digital',
        digitalcore: '⚡ DigitalCore',
        blaze_ott: '🔥 Blaze OTT',
        nexvora: '🌐 Nexvora',
        nanolaroma: '🌸 Nanolaroma',
    };
    document.getElementById('pv-sup-badge').textContent = pvSupLabels[p.supplier_id] || p.supplier_id;
    document.getElementById('pv-duration').textContent = p.duration ? `⏱️ ${p.duration}` : '';

    const durStr = p.duration ? ` • ${p.duration}` : '';
    document.getElementById('pv-tg-title').innerHTML = `${p.emoji || '📦'} <b>${p.name}${durStr}</b>`;
    document.getElementById('pv-tg-price-idr').textContent = idrFormatted;
    document.getElementById('pv-tg-price-usd').textContent = `($${p.our_price.toFixed(2)} USD)`;

    const stockEl = document.getElementById('pv-tg-stock');
    if (stockEl) {
        stockEl.textContent = p.stock > 0 ? `${p.stock} unit` : '0 (Habis)';
        stockEl.className = p.stock > 0 ? 'text-green' : 'text-red';
    }

    // Render Wholesale Pricing in Preview based on our selling price
    const wholesaleBox = document.getElementById('pv-tg-wholesale');
    const wholesaleLines = document.getElementById('pv-tg-wholesale-lines');
    if (wholesaleBox && wholesaleLines) {
        let wsHtml = '';
        const baseSupp = Math.max(0.01, p.supplier_price || 1);
        if (p.wholesale_tiers && Array.isArray(p.wholesale_tiers) && p.wholesale_tiers.length > 0) {
            wsHtml = p.wholesale_tiers.map(t => {
                const minQ = t.minQty || 1;
                const rawP = parseFloat(t.price || p.supplier_price);
                const ratio = minQ === 1 ? 1.0 : Math.min(1.0, rawP / baseSupp);
                const tierUsd = Number((p.our_price * ratio).toFixed(2));
                const tierIdr = Math.ceil(tierUsd * rate / 1000.0) * 1000;
                return `<div class="tg-wholesale-item"><span>• ${minQ}+ unit</span><b>Rp ${tierIdr.toLocaleString('id-ID')} <small style="font-weight:normal;opacity:0.8;">($${tierUsd.toFixed(2)} USD)</small></b></div>`;
            }).join('');
        } else if (p.our_price > 0) {
            const tiers = [{ q: 10, d: 0.95 }, { q: 25, d: 0.90 }, { q: 50, d: 0.85 }];
            wsHtml = tiers.map(t => {
                const tierUsd = Number((p.our_price * t.d).toFixed(2));
                const tierIdr = Math.ceil(tierUsd * rate / 1000.0) * 1000;
                return `<div class="tg-wholesale-item"><span>• ${t.q}+ unit</span><b>Rp ${tierIdr.toLocaleString('id-ID')} <small style="font-weight:normal;opacity:0.8;">($${tierUsd.toFixed(2)} USD)</small></b></div>`;
            }).join('');
        }

        if (wsHtml && p.our_price > 0) {
            wholesaleLines.innerHTML = wsHtml;
            wholesaleBox.style.display = 'flex';
        } else {
            wholesaleBox.style.display = 'none';
        }
    }

    const descBox = document.getElementById('pv-tg-desc');
    const rawDesc = (p.description || '').trim();
    currentPreviewDescText = rawDesc;

    if (descBox) {
        if (rawDesc) {
            const formatted = rawDesc.split('\n')
                .map(l => l.trim())
                .filter(Boolean)
                .map(l => l.startsWith('>') || l.startsWith('•') || l.startsWith('-') ? l : `> • ${l}`)
                .join('\n');
            descBox.textContent = formatted;
            descBox.style.display = 'block';
        } else {
            descBox.textContent = '> • Belum ada deskripsi khusus untuk produk ini.';
        }
    }

    const btnPrice = document.getElementById('pv-btn-price');
    if (btnPrice) btnPrice.textContent = idrFormatted;

    openModal('modal-desc-preview');
}

function copyDescPreviewText() {
    if (!currentPreviewDescText) {
        showToast('⚠️ Belum ada deskripsi untuk disalin');
        return;
    }
    navigator.clipboard.writeText(currentPreviewDescText).then(() => {
        showToast('📋 Deskripsi berhasil disalin ke clipboard!');
    }).catch(() => {
        showToast('Deskripsi: ' + currentPreviewDescText);
    });
}

function openEditFromPreview() {
    closeModal('modal-desc-preview');
    if (currentPreviewProdId) {
        openProductEditModal(currentPreviewProdId);
    }
}

// ── Full Product Modal Editor with Live Mockup ─────────────
let currentEditingProduct = null;

function escapeHtml(str) {
    if (!str) return '';
    return String(str)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;');
}

function guessEmojiFromName(name, category = '') {
    const n = (name || '').toLowerCase();
    const c = (category || '').toLowerCase();
    if (n.includes('chatgpt') || n.includes('gpt') || n.includes('openai')) return '🤖';
    if (n.includes('claude') || n.includes('anthropic')) return '🧠';
    if (n.includes('gemini') || n.includes('google one')) return '✨';
    if (n.includes('midjourney') || n.includes('dall-e') || n.includes('flux')) return '🎨';
    if (n.includes('lovable') || n.includes('bolt') || n.includes('v0')) return '💖';
    if (n.includes('replit') || n.includes('github') || n.includes('cursor')) return '💻';
    if (n.includes('youtube')) return '▶️';
    if (n.includes('spotify')) return '🎧';
    if (n.includes('netflix') || n.includes('disney') || n.includes('prime video')) return '🎬';
    if (n.includes('notion')) return '📓';
    if (n.includes('canva')) return '🎨';
    if (n.includes('figma')) return '📐';
    if (n.includes('adobe') || n.includes('photoshop')) return '🎨';
    if (n.includes('capcut')) return '🎬';
    if (n.includes('nordvpn') || n.includes('nord vpn') || n.includes('hma')) return '🛡️';
    if (n.includes('vpn') || n.includes('wireguard')) return '🔐';
    if (n.includes('v2ray') || n.includes('trojan') || n.includes('shadowsocks')) return '🚀';
    if (n.includes('duolingo')) return '🦉';
    if (n.includes('coursera') || n.includes('udemy')) return '🎓';
    if (n.includes('elevenlabs') || n.includes('voice')) return '🎙️';
    if (n.includes('apple') || n.includes('icloud')) return '🍏';
    if (n.includes('windows') || n.includes('office') || n.includes('microsoft')) return '🪟';
    if (n.includes('api') || n.includes('token')) return '⚡';
    if (c.includes('ai')) return '🤖';
    if (c.includes('stream')) return '▶️';
    if (c.includes('vpn')) return '🛡️';
    if (c.includes('design')) return '🎨';
    if (c.includes('productiv')) return '📓';
    if (c.includes('educat')) return '🦉';
    return '📦';
}

function autoDetectCurrentEditEmoji() {
    const name = document.getElementById('edit-prod-name')?.value || '';
    const cat = document.getElementById('edit-prod-category')?.value || '';
    const emoji = guessEmojiFromName(name, cat);
    setEditEmoji(emoji);
    showToast(`🎨 Ikon disesuaikan: ${emoji}`);
}

function insertFeaturePreset(text) {
    const el = document.getElementById('edit-prod-features');
    if (!el) return;
    const lines = el.value.split('\n').map(l => l.trim()).filter(Boolean);
    if (!lines.includes(text)) {
        lines.push(text);
        el.value = lines.join('\n');
        updateEditLivePreview();
        showToast(`✨ Ditambahkan: ${text}`);
    }
}

function insertDescBullet(text) {
    const el = document.getElementById('edit-prod-desc');
    if (!el) return;
    const lines = el.value.split('\n').map(l => l.trim()).filter(Boolean);
    if (!lines.includes(text)) {
        lines.push(text);
        el.value = lines.join('\n');
        updateEditLivePreview();
        showToast('✨ Bullet rincian ditambahkan');
    }
}

async function resetCurrentProductDescriptionToSupplier() {
    const id = document.getElementById('edit-prod-id')?.value;
    if (!id) {
        showToast('❌ ID produk tidak valid', 'error');
        return;
    }
    showToast('🔄 Mengambil deskripsi asli dari supplier...');
    const res = await fetchAPI(`product/${id}/reset-description`, { method: 'POST' });
    if (res && res.success) {
        const descEl = document.getElementById('edit-prod-desc');
        if (descEl) {
            descEl.value = res.description || '';
            updateEditLivePreview();
        }
        const hintEl = document.getElementById('edit-supplier-desc-hint');
        if (hintEl && res.description) {
            const preview = res.description.length > 200 ? res.description.substring(0, 200) + '...' : res.description;
            hintEl.innerHTML = `<b>🏪 Deskripsi Asli Supplier:</b><br><span style="white-space: pre-wrap; font-family: monospace;">${escapeHtml(preview)}</span>`;
            hintEl.style.display = 'block';
        }
        showToast('✅ Deskripsi produk berhasil dikembalikan ke deskripsi asli supplier!');
        await loadProducts();
    } else {
        showToast(`❌ Gagal mereset deskripsi: ${(res && res.error) || 'Error'}`, 'error');
    }
}

async function restoreAllProductsToSupplierDesc() {
    if (!confirm('⚠️ Apakah Anda yakin ingin me-RESTORE deskripsi SEMUA produk di katalog ke deskripsi asli bawaan supplier masing-masing?\n\nSemua produk akan kembali menggunakan Terms & Conditions resmi dari supplier.')) {
        return;
    }
    showToast('🔄 Memproses restore deskripsi semua produk ke supplier...');
    const res = await fetchAPI('products/reset-all-supplier-descriptions', { method: 'POST' });
    if (res && res.success) {
        showToast(`🎉 ${res.message || 'Semua deskripsi produk berhasil dikembalikan ke bawaan supplier!'}`);
        await loadProducts();
    } else {
        showToast(`❌ Gagal restore: ${(res && res.error) || 'Error'}`, 'error');
    }
}

async function autoFixAllProductIcons() {
    if (!confirm('Auto-set ikon asli ke seluruh produk katalog berdasarkan nama produk?')) return;
    showToast('🔄 Memproses auto-detect ikon...');
    const res = await fetchAPI('products/auto-fix-icons', { method: 'POST' });
    if (res && res.success) {
        showToast(`✅ Berhasil memperbarui ${res.updated} dari ${res.total} ikon produk!`);
        await loadProducts();
    } else {
        showToast('❌ Gagal memperbarui ikon', 'error');
    }
}

async function openProductEditModal(id) {
    const p = await fetchAPI(`product/${id}/detail`);
    if (!p) {
        showToast('❌ Gagal mengambil data produk', 'error');
        return;
    }

    currentEditingProduct = p;

    document.getElementById('edit-prod-id').value = p.id;
    document.getElementById('edit-prod-title').textContent = `📝 Edit: ${p.name}`;
    document.getElementById('edit-prod-emoji').value = p.emoji || '📦';
    document.getElementById('edit-prod-name').value = p.name || '';
    document.getElementById('edit-prod-duration').value = p.duration || '';
    document.getElementById('edit-prod-category').value = p.category || 'AI Tools';
    document.getElementById('edit-prod-supplier').value = p.supplier_id || '';
    document.getElementById('edit-prod-cost').value = p.supplier_price.toFixed(2);
    document.getElementById('edit-prod-price').value = p.our_price.toFixed(2);
    document.getElementById('edit-prod-stock').value = p.stock;

    const featEl = document.getElementById('edit-prod-features');
    if (featEl) {
        if (p.features && Array.isArray(p.features) && p.features.length > 0) {
            featEl.value = p.features.join('\n');
        } else {
            featEl.value = '☑️ Activation Link\n⚡ Instant Delivery\n🌐 Global';
        }
    }

    document.getElementById('edit-prod-desc').value = p.description || '';
    document.getElementById('edit-prod-enabled').checked = !!p.enabled;

    const hintEl = document.getElementById('edit-supplier-desc-hint');
    if (hintEl) {
        if (p.supplier_description && p.supplier_description.trim()) {
            const preview = p.supplier_description.length > 200 ? p.supplier_description.substring(0, 200) + '...' : p.supplier_description;
            hintEl.innerHTML = `<b>🏪 Deskripsi Asli Supplier:</b><br><span style="white-space: pre-wrap; font-family: monospace;">${escapeHtml(preview)}</span>`;
            hintEl.style.display = 'block';
        } else {
            hintEl.style.display = 'none';
        }
    }

    const deleteBtn = document.getElementById('btn-delete-prod');
    if (deleteBtn) {
        if (p.supplier_id === 'manual' || p.supplier_id === 'custom') {
            deleteBtn.style.display = 'inline-flex';
        } else {
            deleteBtn.style.display = 'none';
        }
    }

    switchEditTab('form');
    calcEditMargin();
    updateEditLivePreview();
    openModal('modal-product-edit');
}

function switchEditTab(tab) {
    const tabBtnForm = document.getElementById('tab-btn-form');
    const tabBtnPreview = document.getElementById('tab-btn-preview');
    const colForm = document.getElementById('edit-col-form');
    const colPreview = document.getElementById('edit-col-preview');

    if (tab === 'form') {
        if (tabBtnForm) tabBtnForm.classList.add('active');
        if (tabBtnPreview) tabBtnPreview.classList.remove('active');
        if (colForm) colForm.classList.remove('tab-hidden');
        if (colPreview) colPreview.classList.add('tab-hidden');
    } else {
        if (tabBtnForm) tabBtnForm.classList.remove('active');
        if (tabBtnPreview) tabBtnPreview.classList.add('active');
        if (colForm) colForm.classList.add('tab-hidden');
        if (colPreview) colPreview.classList.remove('tab-hidden');
    }
}

function calcEditMargin() {
    const cost = parseFloat(document.getElementById('edit-prod-cost').value) || 0;
    const price = parseFloat(document.getElementById('edit-prod-price').value) || 0;
    const profit = price - cost;
    const margin = price > 0 ? ((profit / price) * 100).toFixed(1) : 0;
    const rate = currentUsdRate || 16300;
    const priceIdr = Math.ceil(price * rate / 1000.0) * 1000;
    const costIdr = Math.ceil(cost * rate / 1000.0) * 1000;
    const profIdr = Math.max(0, priceIdr - costIdr);

    const el = document.getElementById('edit-prod-margin-preview');
    if (el) {
        el.innerHTML = `Margin: <b class="${margin > 20 ? 'text-green' : 'text-orange'}">${margin}%</b> • Profit Bersih: <b>+$${profit.toFixed(2)}</b> (~Rp ${profIdr.toLocaleString('id-ID')}) per transaksi`;
    }
    updateEditLivePreview();
}

function setEditEmoji(emoji) {
    const el = document.getElementById('edit-prod-emoji');
    if (el) {
        el.value = emoji;
        updateEditLivePreview();
    }
}

function cleanDescText() {
    const textarea = document.getElementById('edit-prod-desc');
    if (!textarea) return;
    const lines = textarea.value.split('\n')
        .map(l => l.trim())
        .filter(Boolean)
        .filter(l => !l.toLowerCase().includes('garansi selama masa aktif'))
        .filter(l => !l.toLowerCase().includes('layanan support 24/7'));
    textarea.value = lines.join('\n');
    updateEditLivePreview();
    showToast('🧹 Deskripsi dirapikan');
}

function formatPreviewLine(str) {
    if (!str) return '';
    let res = str;
    // Replace <tg-emoji emoji-id="...">EMOJI</tg-emoji> or escaped version
    res = res.replace(/(?:&lt;|<)tg-emoji\s+emoji-id=(?:&quot;|")(\d+)(?:&quot;|")(?:&gt;|>)(.*?)(?:&lt;|<)\/tg-emoji(?:&gt;|>)/gi, (m, id, em) => {
        return `<span class="tg-animated-emoji-badge" title="Telegram Animated Emoji #${id}">${em || '⭐'}</span>`;
    });
    // Replace [emoji:ID:EMOJI]
    res = res.replace(/\[emoji:(\d+):?([^\]]*)\]/gi, (m, id, em) => {
        return `<span class="tg-animated-emoji-badge" title="Telegram Animated Emoji #${id}">${em || '⭐'}</span>`;
    });
    // Pure numeric ID
    if (/^\d{10,}$/.test(res.trim())) {
        res = `<span class="tg-animated-emoji-badge" title="Telegram Animated Emoji #${res.trim()}">⭐</span>`;
    }
    return res;
}

function updateEditLivePreview() {
    const emoji = document.getElementById('edit-prod-emoji')?.value.trim() || '📦';
    const name = document.getElementById('edit-prod-name')?.value.trim() || 'Nama Produk';
    const duration = document.getElementById('edit-prod-duration')?.value.trim() || '';
    const costUsd = parseFloat(document.getElementById('edit-prod-cost')?.value) || 0;
    const priceUsd = parseFloat(document.getElementById('edit-prod-price')?.value) || 0;
    const stock = parseInt(document.getElementById('edit-prod-stock')?.value) || 0;
    const featsText = document.getElementById('edit-prod-features')?.value.trim() || '';
    const desc = document.getElementById('edit-prod-desc')?.value.trim() || '';

    const rate = currentUsdRate || 16300;
    const costIdr = Math.ceil(costUsd * rate / 1000.0) * 1000;
    const priceIdr = Math.ceil(priceUsd * rate / 1000.0) * 1000;

    // Update form labels
    const costIdrLabel = document.getElementById('edit-cost-idr-label');
    const priceIdrLabel = document.getElementById('edit-price-idr-label');
    const stockBadgeLabel = document.getElementById('edit-stock-badge-label');
    const rateBadge = document.getElementById('edit-rate-badge');

    if (costIdrLabel) costIdrLabel.textContent = `~Rp ${costIdr.toLocaleString('id-ID')}`;
    if (priceIdrLabel) priceIdrLabel.textContent = `~Rp ${priceIdr.toLocaleString('id-ID')}`;
    if (stockBadgeLabel) {
        stockBadgeLabel.textContent = stock > 0 ? `🟢 ${stock} unit ready` : '🔴 Stok habis';
        stockBadgeLabel.className = stock > 0 ? 'text-green' : 'text-red';
    }
    if (rateBadge) rateBadge.textContent = `Kurs: 1 USD = Rp ${Math.round(rate).toLocaleString('id-ID')}`;

    // Update Right Column Live Telegram Preview
    const durStr = duration ? ` • ${duration}` : '';
    const liveTitle = document.getElementById('live-tg-title');
    const livePriceIdr = document.getElementById('live-tg-price-idr');
    const livePriceUsd = document.getElementById('live-tg-price-usd');
    const liveStock = document.getElementById('live-tg-stock');
    const liveFeats = document.getElementById('live-tg-features');
    const liveDesc = document.getElementById('live-tg-desc');
    const liveFooter = document.getElementById('live-tg-footer-note');
    const liveBtn = document.getElementById('live-tg-btn');

    if (liveTitle) liveTitle.innerHTML = `${formatPreviewLine(emoji)} <b>${escapeHtml(name)}${escapeHtml(durStr)}</b>`;
    if (livePriceIdr) livePriceIdr.textContent = `Rp ${priceIdr.toLocaleString('id-ID')}`;
    if (livePriceUsd) livePriceUsd.textContent = `($${priceUsd.toFixed(2)})`;
    if (liveStock) {
        liveStock.textContent = stock > 0 ? `${stock}` : '0 (Habis)';
        liveStock.className = stock > 0 ? 'text-green' : 'text-red';
    }
    const liveStatus = document.getElementById('live-tg-status');
    if (liveStatus) {
        liveStatus.textContent = stock > 0 ? '✅ READY STOCK' : '🔴 HABIS';
    }
    const liveSummaryName = document.getElementById('live-tg-summary-name');
    if (liveSummaryName) {
        liveSummaryName.innerHTML = `${formatPreviewLine(emoji)} <b>${escapeHtml(name)}${escapeHtml(durStr)}</b>`;
    }
    const liveTotalIdr = document.getElementById('live-tg-total-idr');
    if (liveTotalIdr) liveTotalIdr.textContent = `Rp ${priceIdr.toLocaleString('id-ID')}`;
    const liveBtnPrice = document.getElementById('live-btn-price');
    if (liveBtnPrice) liveBtnPrice.textContent = `Rp ${priceIdr.toLocaleString('id-ID')}`;

    // Render HTML Description Box (matching Telegram <blockquote expandable>)
    if (liveDesc) {
        if (desc) {
            const formattedDesc = desc.split('\n')
                .map(line => line.trim())
                .filter(Boolean)
                .map(line => line.startsWith('•') || line.startsWith('-') || line.startsWith('*') ? line : `• ${line}`)
                .map(line => {
                    const esc = formatPreviewLine(escapeHtml(line));
                    if (esc.includes(':') && !esc.includes('http')) {
                        const idx = esc.indexOf(':');
                        const lead = esc.slice(0, idx + 1);
                        const rest = esc.slice(idx + 1);
                        if (lead.length <= 42 && rest.trim()) return `<b>${lead}</b>${rest}`;
                    }
                    return esc;
                })
                .join('<br>');
            liveDesc.innerHTML = formattedDesc;
            liveDesc.style.display = 'block';
        } else {
            liveDesc.innerHTML = '• High quality, you can hold it<br>• No payment method required for activation<br>• 5TB cloud storage included<br>• Must be redeemed within 24h of purchase';
            liveDesc.style.display = 'block';
        }
    }

    // Render Status Footer & Button ala DS (Image 2)
    if (stock <= 0) {
        if (liveFooter) liveFooter.innerHTML = '🔔 <b>Get notified when this product is back in stock.</b>';
        if (liveBtn) liveBtn.innerHTML = '🔔 Notify Me';
    } else {
        if (liveFooter) liveFooter.innerHTML = '⚡ <i>Dikirim otomatis via bot segera setelah pembayaran.</i>';
        if (liveBtn) liveBtn.innerHTML = `🛍️ Beli Sekarang (<span id="live-btn-price">Rp ${priceIdr.toLocaleString('id-ID')}</span>)`;
    }
}

async function submitProductFullEdit() {
    const id = document.getElementById('edit-prod-id').value;
    const payload = {
        emoji: document.getElementById('edit-prod-emoji').value.trim() || '📦',
        name: document.getElementById('edit-prod-name').value,
        duration: document.getElementById('edit-prod-duration').value,
        category: document.getElementById('edit-prod-category').value,
        supplier_price: parseFloat(document.getElementById('edit-prod-cost').value),
        our_price: parseFloat(document.getElementById('edit-prod-price').value),
        stock: parseInt(document.getElementById('edit-prod-stock').value),
        features: document.getElementById('edit-prod-features')?.value.trim() || '',
        description: document.getElementById('edit-prod-desc')?.value.trim() || '',
        enabled: document.getElementById('edit-prod-enabled').checked,
        is_custom_name: true,
        is_custom_price: true,
    };

    const res = await fetchAPI(`product/${id}/full`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
    });

    if (res && res.success) {
        showToast(`✅ Perubahan "${payload.name}" berhasil disimpan! (Hanya produk ini yang diubah).`);
        closeModal('modal-product-edit');
        await loadProducts();
    } else {
        showToast('❌ Gagal menyimpan detail produk', 'error');
    }
}

// ── 2B. Custom / Manual Products Management ─────────────────

function openAddCustomProductModal() {
    // Reset inputs
    const elName = document.getElementById('add-prod-name');
    const elDur = document.getElementById('add-prod-duration');
    const elCost = document.getElementById('add-prod-cost-idr');
    const elPrice = document.getElementById('add-prod-price-idr');
    const elStock = document.getElementById('add-prod-stock');
    const elEmoji = document.getElementById('add-prod-emoji');
    const elCat = document.getElementById('add-prod-category');
    const elFeats = document.getElementById('add-prod-features');
    const elDesc = document.getElementById('add-prod-desc');
    const elDelivery = document.getElementById('add-prod-delivery-text');
    const elEnabled = document.getElementById('add-prod-enabled');

    if (elName) elName.value = '';
    if (elDur) elDur.value = '';
    if (elCost) elCost.value = '';
    if (elPrice) elPrice.value = '';
    if (elStock) elStock.value = '20';
    if (elEmoji) elEmoji.value = '🎨';
    if (elCat) elCat.value = 'Akun AI & Tools';
    if (elEnabled) elEnabled.checked = true;
    if (elDelivery) elDelivery.value = '';

    if (elFeats) {
        elFeats.value = '💎 100% Legal & Private: Bergaransi resmi selama masa aktif\n⚡ Pengiriman Kilat: Data akun langsung dikirim otomatis\n🌐 Akses Global Bebas IP: Tanpa VPN & support multi-device\n🛡️ Amanah & Terpercaya: Layanan bantuan support 24/7';
    }
    if (elDesc) {
        elDesc.value = '• Aktivasi instan langsung aktif di akun pribadi Anda\n• Akses penuh fitur Pro / Premium tanpa batasan\n• Bebas login di berbagai perangkat';
    }

    const rate = currentUsdRate || 16300;
    const rateBadge = document.getElementById('add-rate-badge');
    if (rateBadge) {
        rateBadge.textContent = `Kurs: 1 USD = Rp ${Math.round(rate).toLocaleString('id-ID')}`;
    }

    const costUsdLabel = document.getElementById('add-cost-usd-label');
    const priceUsdLabel = document.getElementById('add-price-usd-label');
    if (costUsdLabel) costUsdLabel.textContent = '~$0.00 USD';
    if (priceUsdLabel) priceUsdLabel.textContent = '~$0.00 USD';

    calcAddMargin();
    updateAddLivePreview();
    openModal('modal-product-add');
}

function onAddCostIdrChange() {
    const costIdr = parseFloat(document.getElementById('add-prod-cost-idr')?.value) || 0;
    const rate = currentUsdRate || 16300;
    const costUsd = costIdr / rate;
    const label = document.getElementById('add-cost-usd-label');
    if (label) {
        label.textContent = `~$${costUsd.toFixed(2)} USD`;
    }
    calcAddMargin();
}

function onAddPriceIdrChange() {
    const priceIdr = parseFloat(document.getElementById('add-prod-price-idr')?.value) || 0;
    const rate = currentUsdRate || 16300;
    const priceUsd = priceIdr / rate;
    const label = document.getElementById('add-price-usd-label');
    if (label) {
        label.textContent = `~$${priceUsd.toFixed(2)} USD`;
    }
    calcAddMargin();
    updateAddLivePreview();
}

function calcAddMargin() {
    const costIdr = parseFloat(document.getElementById('add-prod-cost-idr')?.value) || 0;
    const priceIdr = parseFloat(document.getElementById('add-prod-price-idr')?.value) || 0;
    const profitIdr = priceIdr - costIdr;
    const margin = priceIdr > 0 ? (((priceIdr - costIdr) / priceIdr) * 100).toFixed(1) : 0;
    const rate = currentUsdRate || 16300;
    const profitUsd = profitIdr / rate;

    const el = document.getElementById('add-prod-margin-preview');
    if (el) {
        const colorClass = margin > 20 ? 'text-green' : (margin > 0 ? 'text-cyan' : 'text-orange');
        el.innerHTML = `Margin: <b class="${colorClass}">${margin}%</b> • Profit Bersih: <b>Rp ${Math.max(0, profitIdr).toLocaleString('id-ID')}</b> (~+$${Math.max(0, profitUsd).toFixed(2)}) per transaksi`;
    }
}

function setAddEmoji(emoji) {
    const el = document.getElementById('add-prod-emoji');
    if (el) {
        el.value = emoji;
        updateAddLivePreview();
    }
}

function autoDetectAddEmoji() {
    const name = (document.getElementById('add-prod-name')?.value || '').toLowerCase();
    let emoji = '📦';

    if (name.includes('canva')) emoji = '🎨';
    else if (name.includes('claude') || name.includes('anthropic')) emoji = '🧠';
    else if (name.includes('chatgpt') || name.includes('gpt') || name.includes('openai')) emoji = '🤖';
    else if (name.includes('gemini') || name.includes('google')) emoji = '✨';
    else if (name.includes('netflix')) emoji = '🎬';
    else if (name.includes('spotify')) emoji = '🎧';
    else if (name.includes('youtube')) emoji = '▶️';
    else if (name.includes('notion')) emoji = '📓';
    else if (name.includes('vpn') || name.includes('nord') || name.includes('express')) emoji = '🛡️';
    else if (name.includes('token') || name.includes('api') || name.includes('key')) emoji = '⚡';
    else if (name.includes('prime') || name.includes('amazon')) emoji = '📦';
    else if (name.includes('disney')) emoji = '🏰';
    else if (name.includes('capcut')) emoji = '✂️';
    else if (name.includes('grammarly') || name.includes('quillbot')) emoji = '✍️';
    else if (name.includes('github') || name.includes('copilot') || name.includes('cursor')) emoji = '💻';
    else if (name.includes('zoom')) emoji = '📹';
    else if (name.includes('apple')) emoji = '🍏';

    setAddEmoji(emoji);
    showToast(`🎨 Ikon disesuaikan otomatis: ${emoji}`);
}

function insertAddFeaturePreset(text) {
    const textarea = document.getElementById('add-prod-features');
    if (!textarea) return;
    const cur = textarea.value.trim();
    if (cur.includes(text)) return;
    textarea.value = cur ? `${cur}\n${text}` : text;
    updateAddLivePreview();
}

function insertAddDescBullet(text) {
    const textarea = document.getElementById('add-prod-desc');
    if (!textarea) return;
    const cur = textarea.value.trim();
    if (cur.includes(text)) return;
    textarea.value = cur ? `${cur}\n${text}` : text;
    updateAddLivePreview();
}

function updateAddLivePreview() {
    const emoji = document.getElementById('add-prod-emoji')?.value.trim() || '🎨';
    const name = document.getElementById('add-prod-name')?.value.trim() || 'Nama Produk Baru';
    const duration = document.getElementById('add-prod-duration')?.value.trim() || '';
    const priceIdr = parseFloat(document.getElementById('add-prod-price-idr')?.value) || 0;
    const stock = parseInt(document.getElementById('add-prod-stock')?.value) || 0;
    const featsText = document.getElementById('add-prod-features')?.value.trim() || '';
    const desc = document.getElementById('add-prod-desc')?.value.trim() || '';

    const rate = currentUsdRate || 16300;
    const priceUsd = priceIdr / rate;

    // Stock badge label in form
    const stockBadge = document.getElementById('add-stock-badge-label');
    if (stockBadge) {
        stockBadge.textContent = stock > 0 ? `🟢 ${stock} unit ready` : '🔴 Stok habis';
        stockBadge.className = stock > 0 ? 'text-green' : 'text-red';
    }

    // Right Column Live Telegram Preview elements
    const durStr = duration ? ` • ${duration}` : '';
    const liveTitle = document.getElementById('add-live-tg-title');
    const livePriceIdr = document.getElementById('add-live-tg-price-idr');
    const livePriceUsd = document.getElementById('add-live-tg-price-usd');
    const liveStock = document.getElementById('add-live-tg-stock');
    const liveFeats = document.getElementById('add-live-tg-features');
    const liveDesc = document.getElementById('add-live-tg-desc');
    const liveBtnPrice = document.getElementById('add-live-btn-price-val');

    if (liveTitle) liveTitle.innerHTML = `${formatPreviewLine(emoji)} <b>${escapeHtml(name)}${escapeHtml(durStr)}</b>`;
    if (livePriceIdr) livePriceIdr.textContent = `Rp ${priceIdr.toLocaleString('id-ID')}`;
    if (livePriceUsd) livePriceUsd.textContent = `($${priceUsd.toFixed(2)} USD)`;
    if (liveStock) {
        liveStock.textContent = stock > 0 ? `${stock} unit` : '0 (Habis)';
        liveStock.className = stock > 0 ? 'text-green' : 'text-red';
    }

    if (liveFeats) {
        const rawF = featsText || '💎 100% Legal & Private\n⚡ Instant Delivery\n🌐 Global';
        const lines = rawF.split('\n').map(l => l.trim()).filter(Boolean);
        liveFeats.innerHTML = lines.map(l => formatPreviewLine(escapeHtml(l))).join('<br>');
    }

    if (liveDesc) {
        if (desc) {
            const formattedDesc = desc.split('\n')
                .map(line => line.trim())
                .filter(Boolean)
                .map(line => line.startsWith('•') || line.startsWith('-') || line.startsWith('*') ? line : `• ${line}`)
                .map(line => formatPreviewLine(escapeHtml(line)))
                .join('<br>');
            liveDesc.innerHTML = formattedDesc;
            liveDesc.style.display = 'block';
        } else {
            liveDesc.innerHTML = '• Aktivasi instan langsung aktif di akun pribadi Anda<br>• Akses penuh fitur Pro / Premium tanpa batasan';
            liveDesc.style.display = 'block';
        }
    }

    if (liveBtnPrice) {
        liveBtnPrice.textContent = `Rp ${priceIdr.toLocaleString('id-ID')}`;
    }
}

async function submitAddCustomProduct() {
    const name = document.getElementById('add-prod-name')?.value.trim();
    const priceIdr = parseFloat(document.getElementById('add-prod-price-idr')?.value);

    if (!name) {
        showToast('⚠️ Nama produk wajib diisi!', 'warning');
        document.getElementById('add-prod-name')?.focus();
        return;
    }

    if (isNaN(priceIdr) || priceIdr <= 0) {
        showToast('⚠️ Harga jual konsumen (Rp) wajib diisi lebih dari 0!', 'warning');
        document.getElementById('add-prod-price-idr')?.focus();
        return;
    }

    const costIdr = parseFloat(document.getElementById('add-prod-cost-idr')?.value) || 0;
    const duration = document.getElementById('add-prod-duration')?.value.trim() || '';
    const emoji = document.getElementById('add-prod-emoji')?.value.trim() || '🎨';
    const category = document.getElementById('add-prod-category')?.value || 'Akun AI & Tools';
    const stock = parseInt(document.getElementById('add-prod-stock')?.value) || 0;
    const features = document.getElementById('add-prod-features')?.value.trim() || '';
    const description = document.getElementById('add-prod-desc')?.value.trim() || '';
    const deliveryText = document.getElementById('add-prod-delivery-text')?.value.trim() || '';
    const enabled = document.getElementById('add-prod-enabled')?.checked ?? true;

    const payload = {
        name: name,
        duration: duration,
        emoji: emoji,
        category: category,
        price_idr: priceIdr,
        cost_idr: costIdr,
        stock: stock,
        features: features,
        description: description,
        delivery_text: deliveryText,
        enabled: enabled
    };

    showToast('⏳ Menyimpan dan mendaftarkan produk custom baru...');

    try {
        const res = await fetchAPI('products/custom/add', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        });

        if (res && res.success) {
            showToast(`✅ Produk custom "${name}" berhasil ditambahkan ke katalog & bot!`);
            closeModal('modal-product-add');
            await loadCanvasLayoutSettings();
            await loadProducts();
        } else {
            showToast(res?.error || '❌ Gagal menambahkan produk custom', 'error');
        }
    } catch (e) {
        showToast(`❌ Error: ${e}`, 'error');
    }
}

async function deleteCurrentProduct() {
    const id = document.getElementById('edit-prod-id')?.value;
    const name = document.getElementById('edit-prod-name')?.value || 'Produk';
    if (!id) return;

    if (!confirm(`⚠️ Hapus produk custom "${name}" secara permanen dari katalog dan bot store?`)) {
        return;
    }

    try {
        const res = await fetchAPI(`product/${id}/delete`, { method: 'POST' });
        if (res && res.success) {
            showToast(`🗑️ Produk "${name}" berhasil dihapus dari katalog & bot store.`);
            closeModal('modal-product-edit');
            await loadCanvasLayoutSettings();
            await loadProducts();
        } else {
            showToast(res?.error || '❌ Gagal menghapus produk', 'error');
        }
    } catch (e) {
        showToast(`❌ Error: ${e}`, 'error');
    }
}

async function deleteProduct(id, name) {
    if (!id) return;
    if (!confirm(`⚠️ Hapus produk "${name || 'ini'}" secara permanen dari database & katalog?`)) {
        return;
    }
    try {
        const res = await fetchAPI(`product/${id}/delete`, { method: 'POST' });
        if (res && res.success) {
            showToast(`🗑️ Produk "${name || id}" berhasil dihapus.`);
            await loadCanvasLayoutSettings();
            await loadProducts();
        } else {
            showToast(res?.error || '❌ Gagal menghapus produk', 'error');
        }
    } catch (e) {
        showToast(`❌ Error: ${e}`, 'error');
    }
}

// ── 3. Suppliers ────────────────────────────────────────────

async function loadSuppliers() {
    const suppliers = await fetchAPI('suppliers');
    if (!suppliers) return;
    cachedSuppliers = suppliers;
    renderSuppliersGrid(suppliers);
}

function renderSuppliersGrid(suppliers) {
    const container = document.getElementById('suppliers-grid');
    if (!container) return;

    if (suppliers.length === 0) {
        container.innerHTML = '<div style="color: var(--text-muted); padding: 20px;">Belum ada supplier terdaftar.</div>';
        return;
    }

    container.innerHTML = suppliers.map(s => {
        const isLiveAPI = (s.id === 'digitalcore' || s.id === 'prime_digital' || s.id === 'blaze_ott' || s.id === 'nexvora' || s.id === 'nanolaroma');
        let syncFn = 'syncDigitalCore()';
        if (s.id === 'prime_digital') syncFn = 'syncPrimeDigital()';
        else if (s.id === 'blaze_ott') syncFn = 'syncBlaze()';
        else if (s.id === 'nexvora') syncFn = 'syncNexvora()';
        else if (s.id === 'nanolaroma') syncFn = 'syncNanolaroma()';

        return `
            <div class="supplier-card" id="sup-card-${s.id}">
                <div class="supplier-header">
                    <div>
                        <div style="font-weight: 700; font-size: 15px;">${s.name}</div>
                        <div style="font-size: 12px; color: var(--text-muted); font-family: monospace;">${s.bot_username}</div>
                    </div>
                    <span class="supplier-status ${s.status === 'active' && !s.needs_deposit ? 'active' : 'low_balance'}"></span>
                </div>

                <div class="supplier-metrics">
                    <div class="metric">
                        <span class="metric-label">Saldo Deposit</span>
                        <span class="metric-value ${s.needs_deposit ? 'text-red' : 'text-green'}" id="sup-bal-${s.id}">
                            $${s.balance.toFixed(2)}
                        </span>
                    </div>
                    <div class="metric">
                        <span class="metric-label">Batas Alert Min</span>
                        <span class="metric-value">$${s.min_balance.toFixed(2)}</span>
                    </div>
                    <div class="metric">
                        <span class="metric-label">Total Pesanan</span>
                        <span class="metric-value">${s.total_orders || 0}</span>
                    </div>
                    <div class="metric">
                        <span class="metric-label">Total Pengeluaran</span>
                        <span class="metric-value">$${(s.total_spent || 0).toFixed(2)}</span>
                    </div>
                </div>

                <div style="display: flex; gap: 8px; margin-top: 14px;">
                    <button class="btn btn-sm btn-accent" onclick="openBalanceModal('${s.id}', '${s.name}')" style="flex: 1;">
                        💰 Atur Saldo
                    </button>
                    ${isLiveAPI ? `
                        <button class="btn btn-sm btn-secondary" onclick="${syncFn}">
                            🔄 Sync
                        </button>
                    ` : ''}
                </div>
            </div>
        `;
    }).join('');
}

function openAddSupplierModal() {
    document.getElementById('add-sup-username').value = '';
    document.getElementById('add-sup-name').value = '';
    document.getElementById('add-sup-balance').value = '0.00';
    document.getElementById('add-sup-alert').value = '10.00';
    openModal('modal-add-supplier');
}

async function submitAddSupplier() {
    const rawUser = document.getElementById('add-sup-username').value.trim();
    const name = document.getElementById('add-sup-name').value.trim();
    const balance = parseFloat(document.getElementById('add-sup-balance').value) || 0.0;
    const minAlert = parseFloat(document.getElementById('add-sup-alert').value) || 10.0;

    if (!rawUser) {
        showToast('⚠️ Masukkan username bot supplier (@bot)', 'error');
        return;
    }

    const res = await fetchAPI('supplier/add', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
            bot_username: rawUser,
            name: name,
            balance: balance,
            min_balance: minAlert,
        })
    });

    if (res && res.success) {
        showToast(`✅ Supplier ${res.supplier.name} berhasil didaftarkan!`);
        closeModal('modal-add-supplier');
        await loadSuppliers();
    } else {
        showToast(`❌ Gagal: ${res?.error || 'Tidak dapat mendaftarkan supplier'}`, 'error');
    }
}

function openBalanceModal(supplierId, supplierName) {
    document.getElementById('balance-supplier-id').value = supplierId;
    document.getElementById('balance-modal-desc').textContent = 
        `Perbarui catatan deposit modal untuk mitra: ${supplierName}`;
    document.getElementById('balance-amount').value = '';
    openModal('modal-balance');
}

async function submitBalanceAdjust() {
    const supId = document.getElementById('balance-supplier-id').value;
    const action = document.getElementById('balance-action').value;
    const amount = parseFloat(document.getElementById('balance-amount').value);

    if (isNaN(amount) || amount <= 0) {
        showToast('⚠️ Masukkan nominal saldo yang valid', 'error');
        return;
    }

    const res = await fetchAPI(`supplier/${supId}/balance`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action, amount }),
    });

    if (res && res.success) {
        showToast(`✅ Saldo supplier diperbarui: $${res.balance.toFixed(2)}`);
        closeModal('modal-balance');
        await loadSuppliers();
        await loadOverview();
    } else {
        showToast('❌ Gagal memperbarui saldo supplier', 'error');
    }
}

// ── 4. Settings & Payment ───────────────────────────────────

async function loadPaymentSettings() {
    const settings = await fetchAPI('settings/payment');
    if (!settings) return;

    // Checkboxes
    document.getElementById('set-qris-active').checked = settings.payment_qris_active === '1';
    document.getElementById('set-dana-active').checked = settings.payment_dana_active === '1';
    document.getElementById('set-bank-active').checked = settings.payment_bank_active === '1';

    // Midtrans Settings
    if (document.getElementById('set-midtrans-active')) {
        document.getElementById('set-midtrans-active').checked = settings.payment_midtrans_active === '1';
        document.getElementById('set-midtrans-mode').value = settings.payment_midtrans_mode || 'sandbox';
        document.getElementById('set-midtrans-server-key').value = settings.payment_midtrans_server_key || '';
        document.getElementById('set-midtrans-client-key').value = settings.payment_midtrans_client_key || '';
        document.getElementById('set-midtrans-merchant-id').value = settings.payment_midtrans_merchant_id || '';
    }

    // Tripay Settings
    if (document.getElementById('set-tripay-active')) {
        document.getElementById('set-tripay-active').checked = settings.payment_tripay_active === '1';
        document.getElementById('set-tripay-mode').value = settings.payment_tripay_mode || 'sandbox';
        document.getElementById('set-tripay-merchant-code').value = settings.payment_tripay_merchant_code || '';
        document.getElementById('set-tripay-api-key').value = settings.payment_tripay_api_key || '';
        document.getElementById('set-tripay-private-key').value = settings.payment_tripay_private_key || '';
    }

    // Inputs
    if (document.getElementById('set-qris-name')) {
        document.getElementById('set-qris-name').value = settings.payment_qris_name || 'Heyalk Store QRIS';
    }
    document.getElementById('set-qris-content').value = settings.payment_qris_content || '00020101021126570011ID.DANA.WWW011893600915303655626402090365562640303UMI51440014ID.CO.QRIS.WWW0215ID10266287790130303UMI5204481453033605802ID5919heyalkstore, Konter6009Purworejo61055426563041589';
    if (document.getElementById('set-dana-secret')) {
        document.getElementById('set-dana-secret').value = settings.payment_dana_webhook_secret || 'heyalk_dana_sec_2026';
    }
    document.getElementById('set-dana-number').value = settings.payment_dana_number || '';
    document.getElementById('set-dana-name').value = settings.payment_dana_name || '';
    document.getElementById('set-bank-name').value = settings.payment_bank_name || '';
    document.getElementById('set-bank-account').value = settings.payment_bank_account || '';
    document.getElementById('set-bank-holder').value = settings.payment_bank_holder || '';
    document.getElementById('set-usd-rate').value = settings.payment_usd_to_idr || '16200';
    document.getElementById('set-store-channel').value = (settings.payment_store_channel && settings.payment_store_channel !== 'none') ? settings.payment_store_channel : '';

    await loadMenuIconSettings();
    await loadWelcomeMessageSettings();
    await loadSystemModesSettings();
    await loadDefaultProductDesc();
}

// Utility: convert underscore API key to dash HTML id and vice versa
function keyToDashId(key) { return key.replace(/_/g, '-'); }
function dashIdToKey(id) { return id.replace(/-/g, '_'); }

async function loadMenuIconSettings() {
    const icons = await fetchAPI('settings/menu-icons');
    if (!icons) return;

    for (const [key, val] of Object.entries(icons)) {
        // Try both underscore (icon_menu_store) and dash (icon-menu-store) variants
        let input = document.getElementById(key) || document.getElementById(keyToDashId(key));
        if (input) {
            input.value = val || '';
        }
    }
}

function setIconField(fieldId, value) {
    const input = document.getElementById(fieldId);
    if (input) {
        input.value = value;
    }
}

async function saveMenuIconsSettings() {
    const keys = [
        'icon_menu_store', 'icon_menu_orders', 'icon_menu_balance',
        'icon_menu_notifications', 'icon_menu_lang', 'icon_menu_support',
        'icon_menu_api', 'icon_menu_home', 'icon_menu_back', 'icon_menu_refresh',
        'icon_cat_all', 'icon_cat_ai', 'icon_cat_api', 'icon_cat_stream',
        'icon_cat_vpn', 'icon_cat_prod'
    ];
    const payload = {};
    keys.forEach(k => {
        // Try both underscore and dash variants of the element ID
        const el = document.getElementById(k) || document.getElementById(keyToDashId(k));
        if (el) payload[k] = el.value.trim();
    });

    const res = await fetchAPI('settings/menu-icons', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
    });

    if (res && res.success) {
        showToast('✅ Semua ikon menu & navigasi bot berhasil disimpan!');
    } else {
        showToast('❌ Gagal menyimpan ikon menu', 'error');
    }
}

// ── Welcome Message Settings ────────────────────────────────

async function loadWelcomeMessageSettings() {
    const data = await fetchAPI('settings/welcome-message');
    if (!data) return;

    const input = document.getElementById('welcome-message-input');
    if (input) {
        input.value = data.text || '';
    }
    updateWelcomeLivePreview();
}

async function saveWelcomeMessageSettings() {
    const input = document.getElementById('welcome-message-input');
    if (!input) return;

    const text = input.value.trim();
    const res = await fetchAPI('settings/welcome-message', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text: text }),
    });

    if (res && res.success) {
        showToast('✅ Deskripsi menu utama bot berhasil disimpan! Animasi emoji Telegram aktif.');
    } else {
        showToast('❌ Gagal menyimpan deskripsi menu utama', 'error');
    }
}

async function resetWelcomeMessageToDefault() {
    const data = await fetchAPI('settings/welcome-message');
    if (data && data.default_text) {
        const input = document.getElementById('welcome-message-input');
        if (input) input.value = data.default_text;
        updateWelcomeLivePreview();
        showToast('🔄 Teks diatur ulang ke default. Klik "Simpan" untuk menerapkan.');
    }
}

function insertWelcomeTag(type) {
    const input = document.getElementById('welcome-message-input');
    if (!input) return;

    let snippet = '';
    if (type === 'header') {
        snippet = '👑 <b>HEYALK STORE — OFFICIAL DIGITAL MARKET</b>\n';
    } else if (type === 'tagline') {
        snippet = '💎 <b>Amanah • 🛡️ Terpercaya • ⚡ Cepat & Instan</b>\n━━━━━━━━━━━━━━━━━━━━\n';
    } else if (type === 'blockquote') {
        snippet = '<blockquote>✨ <b>Sorotan Layanan:</b>\n• Akun Resmi Privat & Garansi Aktif\n• Pengiriman Instan Otomatis 24/7</blockquote>\n';
    } else if (type === 'anim_lightning') {
        snippet = '<tg-emoji emoji-id="5368324170671202286">⚡</tg-emoji> ';
    } else if (type === 'anim_shield') {
        snippet = '<tg-emoji emoji-id="5368324170671202287">🛡️</tg-emoji> ';
    } else if (type === 'anim_star') {
        snippet = '<tg-emoji emoji-id="5368324170671202288">⭐</tg-emoji> ';
    }

    const start = input.selectionStart || 0;
    const end = input.selectionEnd || 0;
    const current = input.value;
    input.value = current.substring(0, start) + snippet + current.substring(end);
    input.focus();
    input.selectionStart = input.selectionEnd = start + snippet.length;
    updateWelcomeLivePreview();
}

function updateWelcomeLivePreview() {
    const input = document.getElementById('welcome-message-input');
    const preview = document.getElementById('welcome-live-preview-body');
    if (!preview) return;

    let val = input ? input.value : '';
    if (!val.trim()) {
        preview.textContent = 'Tulis pesan sambutan di sebelah kiri...';
        return;
    }

    // Convert <tg-emoji> to badge
    val = val.replace(/<tg-emoji\s+emoji-id="([^"]+)">([\s\S]*?)<\/tg-emoji>/gi, (m, id, inner) => {
        return `<span class="tg-animated-emoji-badge" title="Telegram Animated Emoji ID: ${id}">${inner || '⭐'}</span>`;
    });

    // Convert <blockquote> to style
    val = val.replace(/<blockquote>([\s\S]*?)<\/blockquote>/gi, (m, inner) => {
        return `<div style="border-left: 3px solid #60a5fa; background: rgba(59, 130, 246, 0.1); padding: 6px 10px; margin: 6px 0; border-radius: 4px;">${inner}</div>`;
    });

    preview.innerHTML = val;
}

// ── System Modes (Sandbox & Auto Confirm) ───────────────────

async function loadSystemModesSettings() {
    const data = await fetchAPI('settings/system-modes');
    if (!data) return;

    const testCb = document.getElementById('setting-test-mode');
    const autoCb = document.getElementById('setting-auto-confirm');
    if (testCb) testCb.checked = Boolean(data.test_mode);
    if (autoCb) autoCb.checked = Boolean(data.auto_confirm_payment);
}

async function saveSystemModesSettings() {
    const testCb = document.getElementById('setting-test-mode');
    const autoCb = document.getElementById('setting-auto-confirm');

    const payload = {
        test_mode: testCb ? testCb.checked : false,
        auto_confirm_payment: autoCb ? autoCb.checked : false,
    };

    const res = await fetchAPI('settings/system-modes', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
    });

    if (res && res.success) {
        showToast(`✅ Mode sistem berhasil disimpan! (Test Mode: ${payload.test_mode ? 'AKTIF' : 'NONAKTIF'})`);
    } else {
        showToast('❌ Gagal menyimpan mode sistem', 'error');
    }
}

async function duplicateFeaturesToAllProducts() {
    const id = document.getElementById('edit-prod-id').value;
    const featsText = document.getElementById('edit-prod-features')?.value.trim() || '';
    const title = document.getElementById('edit-prod-name')?.value.trim() || 'Produk';

    if (!featsText) {
        showToast('⚠️ Fitur/ikon produk masih kosong!', 'warning');
        return;
    }

    const previewList = featsText.split('\n').filter(Boolean).map(l => `• ${l.trim()}`).join('\n');
    const msg = `Apakah Anda yakin ingin menyalin template ikon/fitur dari "${title}" ke SEMUA produk lain?\n\nTemplate ikon yang akan disalin:\n${previewList}\n\n🛡️ PENTING: Deskripsi khusus masing-masing produk (akun, terms, spesifikasi) TETAP AMAN dan TIDAK akan diubah.`;

    if (!confirm(msg)) return;

    const res = await fetchAPI('products/apply-features-template', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
            source_product_id: parseInt(id) || 0,
            features: featsText
        }),
    });

    if (res && res.success) {
        showToast(`🎉 Berhasil menyalin template ikon ke ${res.updated_count} produk! Deskripsi masing-masing produk tetap terjaga.`);
    } else {
        showToast('❌ Gagal menerapkan template fitur ke produk lain', 'error');
    }
}

// ── Default Product Description Template ────────────────────

async function loadDefaultProductDesc() {
    const data = await fetchAPI('settings/default-product-desc');
    if (!data) return;
    const input = document.getElementById('default-product-desc-input');
    if (input) input.value = data.description || '';
}

async function runAutoRefillDescriptions() {
    const btn = document.getElementById('btn-auto-refill-desc');
    if (btn) {
        btn.disabled = true;
        btn.textContent = '⏳ Memindai & Mengisi Deskripsi...';
    }
    const res = await fetchAPI('products/auto-refill-descriptions', { method: 'POST' });
    if (btn) {
        btn.disabled = false;
        btn.textContent = '⚡ Auto-Refill Deskripsi Kosong Sekarang';
    }
    if (res && res.success) {
        showToast(`✅ ${res.message}`);
        if (typeof loadProducts === 'function') await loadProducts();
    } else {
        showToast('❌ Gagal menjalankan auto-refill deskripsi', 'error');
    }
}

async function autoGenCurrentProductDescription() {
    if (!currentEditingProduct || !currentEditingProduct.id) return;
    const btn = document.getElementById('btn-autogen-prod-desc');
    if (btn) {
        btn.disabled = true;
        btn.textContent = '⏳ Menganalisis...';
    }
    const res = await fetchAPI(`product/${currentEditingProduct.id}/autogen-description`, { method: 'POST' });
    if (btn) {
        btn.disabled = false;
        btn.textContent = '🤖 Auto-Generate dari Produk Sejenis';
    }
    if (res && res.success) {
        const descEl = document.getElementById('edit-prod-desc');
        if (descEl) descEl.value = res.description || '';
        updateEditLivePreview();
        showToast(`✅ ${res.message}`);
    } else {
        showToast(`⚠️ ${res?.error || 'Belum ditemukan produk sejenis'}`, 'warning');
    }
}

async function saveDefaultProductDesc() {
    const input = document.getElementById('default-product-desc-input');
    if (!input) return;
    const desc = input.value.trim();
    if (!desc) {
        showToast('⚠️ Template deskripsi tidak boleh kosong', 'warning');
        return;
    }
    const res = await fetchAPI('settings/default-product-desc', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ description: desc }),
    });
    if (res && res.success) {
        showToast('✅ Template deskripsi default berhasil disimpan!');
    } else {
        showToast('❌ Gagal menyimpan template deskripsi', 'error');
    }
}

async function resetDefaultProductDesc() {
    const data = await fetchAPI('settings/default-product-desc');
    if (data && data.default_template) {
        const input = document.getElementById('default-product-desc-input');
        if (input) input.value = data.default_template;
        showToast('🔄 Template direset ke default. Klik "Simpan" untuk menerapkan.');
    }
}

async function applyDefaultDescToAllProducts() {
    const input = document.getElementById('default-product-desc-input');
    if (!input || !input.value.trim()) {
        showToast('⚠️ Template deskripsi belum diisi!', 'warning');
        return;
    }
    const desc = input.value.trim();
    const previewLines = desc.split('\n').filter(Boolean).map(l => `• ${l.trim()}`).join('\n');
    const msg = `⚠️ PERHATIAN: Ini akan MENGGANTI deskripsi SEMUA produk dengan template berikut:\n\n${previewLines}\n\nLanjutkan?`;
    if (!confirm(msg)) return;

    const res = await fetchAPI('products/apply-default-desc', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ description: desc }),
    });
    if (res && res.success) {
        showToast(`🎉 ${res.message || 'Deskripsi berhasil diterapkan ke semua produk!'}`);
    } else {
        showToast(`❌ ${res?.error || 'Gagal menerapkan deskripsi'}`, 'error');
    }
}

function insertDefaultDescSnippet(type) {
    const input = document.getElementById('default-product-desc-input');
    if (!input) return;
    const snippets = {
        'activation': '☑️ Activation Link',
        'instant': '⚡ Instant Delivery',
        'global': '🌐 Global Access',
        'guarantee': '🛡️ Official & Guaranteed',
        'support': '📩 24/7 Customer Support',
        'anim_check': '<tg-emoji emoji-id="5368324170671202286">✅</tg-emoji> Premium Verified',
    };
    const snippet = snippets[type] || '';
    if (!snippet) return;
    const val = input.value;
    const newLine = val && !val.endsWith('\n') ? '\n' : '';
    input.value = val + newLine + snippet;
    input.focus();
}

// ── Features Template from Settings Page ────────────────────

function insertSettingsFeatureSnippet(text) {
    const input = document.getElementById('settings-features-template');
    if (!input) return;
    const val = input.value;
    const newLine = val && !val.endsWith('\n') ? '\n' : '';
    input.value = val + newLine + text;
    input.focus();
}

async function applyFeaturesTemplateFromSettings() {
    const input = document.getElementById('settings-features-template');
    if (!input || !input.value.trim()) {
        showToast('⚠️ Template fitur belum diisi! Tulis minimal satu baris fitur.', 'warning');
        return;
    }
    const featsText = input.value.trim();
    const previewList = featsText.split('\n').filter(Boolean).map(l => `• ${l.trim()}`).join('\n');
    const msg = `Apakah Anda yakin ingin menyalin template fitur/ikon ini ke SEMUA produk?\n\n${previewList}\n\n🛡️ PENTING: Deskripsi khusus masing-masing produk (akun, terms, spesifikasi) TETAP AMAN dan TIDAK akan diubah.`;
    if (!confirm(msg)) return;

    const res = await fetchAPI('products/apply-features-template', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
            source_product_id: 0,
            features: featsText
        }),
    });
    if (res && res.success) {
        showToast(`🎉 Berhasil menyalin template fitur ke ${res.updated_count} produk! Deskripsi masing-masing produk tetap terjaga.`);
    } else {
        showToast('❌ Gagal menerapkan template fitur', 'error');
    }
}

async function savePaymentSettings() {
    const qrisNameElem = document.getElementById('set-qris-name');
    const midtransActiveElem = document.getElementById('set-midtrans-active');
    const midtransModeElem = document.getElementById('set-midtrans-mode');
    const midtransServerKeyElem = document.getElementById('set-midtrans-server-key');
    const midtransClientKeyElem = document.getElementById('set-midtrans-client-key');
    const midtransMerchantIdElem = document.getElementById('set-midtrans-merchant-id');

    const tripayActiveElem = document.getElementById('set-tripay-active');
    const tripayModeElem = document.getElementById('set-tripay-mode');
    const tripayMcodeElem = document.getElementById('set-tripay-merchant-code');
    const tripayApiKeyElem = document.getElementById('set-tripay-api-key');
    const tripayPrivKeyElem = document.getElementById('set-tripay-private-key');

    const payload = {
        payment_qris_active: document.getElementById('set-qris-active').checked ? '1' : '0',
        payment_qris_name: qrisNameElem ? qrisNameElem.value.trim() : 'Heyalk Store QRIS',
        payment_qris_content: document.getElementById('set-qris-content').value.trim(),
        payment_dana_webhook_secret: document.getElementById('set-dana-secret') ? document.getElementById('set-dana-secret').value.trim() : 'heyalk_dana_sec_2026',
        payment_midtrans_active: midtransActiveElem && midtransActiveElem.checked ? '1' : '0',
        payment_midtrans_mode: midtransModeElem ? midtransModeElem.value : 'sandbox',
        payment_midtrans_server_key: midtransServerKeyElem ? midtransServerKeyElem.value.trim() : '',
        payment_midtrans_client_key: midtransClientKeyElem ? midtransClientKeyElem.value.trim() : '',
        payment_midtrans_merchant_id: midtransMerchantIdElem ? midtransMerchantIdElem.value.trim() : '',
        payment_tripay_active: tripayActiveElem && tripayActiveElem.checked ? '1' : '0',
        payment_tripay_mode: tripayModeElem ? tripayModeElem.value : 'sandbox',
        payment_tripay_merchant_code: tripayMcodeElem ? tripayMcodeElem.value.trim() : '',
        payment_tripay_api_key: tripayApiKeyElem ? tripayApiKeyElem.value.trim() : '',
        payment_tripay_private_key: tripayPrivKeyElem ? tripayPrivKeyElem.value.trim() : '',
        payment_dana_active: document.getElementById('set-dana-active').checked ? '1' : '0',
        payment_dana_number: document.getElementById('set-dana-number').value.trim(),
        payment_dana_name: document.getElementById('set-dana-name').value.trim(),
        payment_bank_active: document.getElementById('set-bank-active').checked ? '1' : '0',
        payment_bank_name: document.getElementById('set-bank-name').value.trim(),
        payment_bank_account: document.getElementById('set-bank-account').value.trim(),
        payment_bank_holder: document.getElementById('set-bank-holder').value.trim(),
        payment_usd_to_idr: document.getElementById('set-usd-rate').value.trim() || '16200',
        payment_store_channel: document.getElementById('set-store-channel').value.trim() || 'none',
    };

    const res = await fetchAPI('settings/payment', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
    });

    if (res && res.success) {
        showToast('✅ Semua pengaturan pembayaran berhasil disimpan!');
    } else {
        showToast('❌ Gagal menyimpan pengaturan pembayaran', 'error');
    }
}

function copyTripayWebhook() {
    const input = document.getElementById('tripay-webhook-url');
    if (input) {
        navigator.clipboard.writeText(input.value);
        showToast('📋 URL Callback Tripay berhasil disalin!');
    }
}

function copyMidtransWebhook() {
    const input = document.getElementById('midtrans-webhook-url');
    if (input) {
        navigator.clipboard.writeText(input.value);
        showToast('📋 URL Notification Midtrans berhasil disalin!');
    }
}

// ── Promo Campaign (Canva & CapCut Lead Magnets) ─────────────

function switchCampaignTab(tab) {
    const blockCanva = document.getElementById('campaign-block-canva');
    const blockCapcut = document.getElementById('campaign-block-capcut');
    const btnCanva = document.getElementById('btn-tab-canva');
    const btnCapcut = document.getElementById('btn-tab-capcut');

    if (tab === 'capcut') {
        if (blockCanva) blockCanva.style.display = 'none';
        if (blockCapcut) blockCapcut.style.display = 'block';
        if (btnCanva) {
            btnCanva.classList.remove('btn-accent');
            btnCanva.classList.add('btn-secondary');
            btnCanva.style.background = '';
            btnCanva.style.color = '';
        }
        if (btnCapcut) {
            btnCapcut.classList.remove('btn-secondary');
            btnCapcut.classList.add('btn-accent');
            btnCapcut.style.background = '';
            btnCapcut.style.color = '';
        }
        loadCapcutPromoSettings();
    } else {
        if (blockCanva) blockCanva.style.display = 'block';
        if (blockCapcut) blockCapcut.style.display = 'none';
        if (btnCanva) {
            btnCanva.classList.remove('btn-secondary');
            btnCanva.classList.add('btn-accent');
            btnCanva.style.background = '';
            btnCanva.style.color = '';
        }
        if (btnCapcut) {
            btnCapcut.classList.remove('btn-accent');
            btnCapcut.classList.add('btn-secondary');
            btnCapcut.style.background = '';
            btnCapcut.style.color = '';
        }
        loadCanvaPromoSettings();
    }
}

async function loadPromoCampaignSettings() {
    await Promise.all([
        loadCanvaPromoSettings(),
        loadCapcutPromoSettings()
    ]);
}

// ── Promo Canva Pro Lead Magnet ─────────────────────────────

async function loadCanvaPromoSettings() {
    const res = await fetchAPI('promo/canva');
    if (!res || !res.settings) return;
    const s = res.settings;
    const stats = res.stats || {};
    const totalClaims = stats.total_claims || 0;
    const isEnabled = s.enabled === '1';
    const hideAfter = s.hide_after_claim || '0';
    const link = s.credentials || s.link || 'tidyfalconma41@capcutz.id|masuk123';
    const btnText = s.btn_text || '🎁 KLAIM CANVA PRO GRATIS';
    const guide = s.guide || '';

    // 1. Populate dedicated section controls
    const dashLinkEl = document.getElementById('canva-dash-link');
    if (dashLinkEl) dashLinkEl.value = link;

    const dashBtnTextEl = document.getElementById('canva-dash-btn-text');
    if (dashBtnTextEl) dashBtnTextEl.value = btnText;

    const dashEnabledEl = document.getElementById('canva-dash-enabled');
    if (dashEnabledEl) dashEnabledEl.checked = isEnabled;

    const dashHideAfterEl = document.getElementById('canva-dash-hide-after');
    if (dashHideAfterEl) dashHideAfterEl.value = hideAfter;

    const dashGuideEl = document.getElementById('canva-dash-guide');
    if (dashGuideEl) dashGuideEl.value = guide;

    // Stat cards & badges in dedicated section
    const dashTotalEl = document.getElementById('canva-stat-total');
    if (dashTotalEl) dashTotalEl.textContent = `${totalClaims} Orang`;

    const dashHdrBadge = document.getElementById('canva-header-badge');
    if (dashHdrBadge) dashHdrBadge.textContent = `👥 ${totalClaims} Member Telah Klaim`;

    const dashStatusTextEl = document.getElementById('canva-stat-status-text');
    if (dashStatusTextEl) {
        dashStatusTextEl.textContent = isEnabled ? '🟢 Aktif Berjalan' : '🔴 Nonaktif';
        dashStatusTextEl.style.color = isEnabled ? '#34d399' : '#f87171';
    }

    const dashModeTextEl = document.getElementById('canva-stat-mode-text');
    if (dashModeTextEl) {
        dashModeTextEl.textContent = hideAfter === '1' ? 'Sembunyikan Tombol' : 'Tampil Tanda Centang';
    }

    // 2. Populate modal-key controls
    const modalLinkEl = document.getElementById('modal-input-canva-link');
    if (modalLinkEl) modalLinkEl.value = link;

    const modalBadgeEl = document.getElementById('modal-canva-status-badge');
    if (modalBadgeEl) {
        modalBadgeEl.textContent = isEnabled ? 'Aktif' : 'Nonaktif';
        modalBadgeEl.className = isEnabled ? 'badge badge-success' : 'badge badge-danger';
    }

    const modalClaimsCountEl = document.getElementById('modal-canva-claims-count');
    if (modalClaimsCountEl) modalClaimsCountEl.textContent = `👥 ${totalClaims} Member telah klaim`;

    // 3. Populate settings card controls
    const setEnabledEl = document.getElementById('set-canva-enabled');
    if (setEnabledEl) setEnabledEl.checked = isEnabled;

    const setHideAfterEl = document.getElementById('set-canva-hide-after');
    if (setHideAfterEl) setHideAfterEl.value = hideAfter;

    const setBtnTextEl = document.getElementById('set-canva-btn-text');
    if (setBtnTextEl) setBtnTextEl.value = btnText;

    const setLinkEl = document.getElementById('set-canva-link');
    if (setLinkEl) setLinkEl.value = link;

    const setGuideEl = document.getElementById('set-canva-guide');
    if (setGuideEl) setGuideEl.value = guide;

    const badgeEl = document.getElementById('canva-stats-badge');
    if (badgeEl) badgeEl.textContent = `👥 ${totalClaims} Klaim`;

    // 4. Populate recent claims table in dedicated section
    const tbody = document.getElementById('canva-recent-claims-tbody');
    if (tbody) {
        const recent = stats.recent_claims || [];
        if (recent.length === 0) {
            tbody.innerHTML = `<tr><td colspan="4" style="text-align: center; color: var(--text-muted); padding: 20px;">Belum ada member yang mengklaim promo ini.</td></tr>`;
        } else {
            tbody.innerHTML = recent.map(r => {
                const name = r.first_name || r.username || 'User';
                const uname = r.username ? `@${r.username}` : '-';
                const dt = (r.claimed_at || '').substring(0, 16).replace('T', ' ');
                return `<tr>
                    <td><code>${r.user_id}</code></td>
                    <td><b>${escapeHtml(name)}</b> <span style="color: var(--text-muted); font-size: 11px;">(${escapeHtml(uname)})</span></td>
                    <td>${dt}</td>
                    <td><button type="button" class="btn btn-sm btn-secondary" onclick="quickResetCanvaUser('${r.user_id}')" style="padding: 2px 8px; font-size: 11px;">Reset Jatah</button></td>
                </tr>`;
            }).join('');
        }
    }
}

async function saveCanvaPromoSettings() {
    const linkVal = (document.getElementById('canva-dash-link')?.value || document.getElementById('set-canva-link')?.value || '').trim();
    const isEnabled = document.getElementById('canva-dash-enabled') ? (document.getElementById('canva-dash-enabled').checked ? '1' : '0') : (document.getElementById('set-canva-enabled')?.checked ? '1' : '0');
    const hideAfter = document.getElementById('canva-dash-hide-after')?.value || document.getElementById('set-canva-hide-after')?.value || '0';
    const btnText = (document.getElementById('canva-dash-btn-text')?.value || document.getElementById('set-canva-btn-text')?.value || '🎁 KLAIM CANVA PRO GRATIS').trim();
    const guide = (document.getElementById('canva-dash-guide')?.value || document.getElementById('set-canva-guide')?.value || '').trim();

    const payload = {
        enabled: isEnabled,
        hide_after_claim: hideAfter,
        btn_text: btnText,
        link: linkVal,
        credentials: linkVal,
        guide: guide,
    };

    const res = await fetchAPI('promo/canva', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
    });

    if (res && res.success) {
        showToast('✅ Pengaturan Promo Canva Pro berhasil disimpan!');
        await loadCanvaPromoSettings();
    } else {
        showToast('❌ Gagal menyimpan pengaturan promo Canva', 'error');
    }
}

async function saveCanvaLinkFromModal() {
    const linkInput = document.getElementById('modal-input-canva-link');
    const linkVal = linkInput ? linkInput.value.trim() : '';
    if (!linkVal) {
        showToast('⚠️ Masukkan tautan invite Canva terlebih dahulu', 'warning');
        return;
    }
    const btn = document.getElementById('btn-save-modal-canva');
    if (btn) btn.disabled = true;

    const res = await fetchAPI('promo/canva', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ link: linkVal }),
    });

    if (btn) btn.disabled = false;

    if (res && res.success) {
        showToast('✅ Link Invite Canva Pro berhasil diperbarui!');
        await loadCanvaPromoSettings();
    } else {
        showToast('❌ Gagal menyimpan tautan Canva Pro', 'error');
    }
}

function testOpenCanvaLink() {
    const url = document.getElementById('canva-dash-link')?.value?.trim();
    if (url && url.startsWith('http')) {
        window.open(url, '_blank');
    } else {
        showToast('⚠️ Masukkan tautan yang valid terlebih dahulu', 'warning');
    }
}

function copyCanvaLink() {
    const input = document.getElementById('canva-dash-link');
    if (input && input.value.trim()) {
        navigator.clipboard.writeText(input.value.trim());
        showToast('📋 Link Invite Canva Pro berhasil disalin!');
    } else {
        showToast('⚠️ Belum ada tautan untuk disalin', 'warning');
    }
}

function copyCanvaDeepLink() {
    const input = document.getElementById('canva-dash-deeplink');
    if (input) {
        navigator.clipboard.writeText(input.value.trim());
        showToast('📋 Link Promosi Telegram Bot berhasil disalin! Siap dipasang di WA/Sosmed.');
    }
}

function updateCanvaStatPreviews() {
    const isEnabled = document.getElementById('canva-dash-enabled')?.checked;
    const hideAfter = document.getElementById('canva-dash-hide-after')?.value;

    const dashStatusTextEl = document.getElementById('canva-stat-status-text');
    if (dashStatusTextEl) {
        dashStatusTextEl.textContent = isEnabled ? '🟢 Aktif Berjalan' : '🔴 Nonaktif';
        dashStatusTextEl.style.color = isEnabled ? '#34d399' : '#f87171';
    }

    const dashModeTextEl = document.getElementById('canva-stat-mode-text');
    if (dashModeTextEl) {
        dashModeTextEl.textContent = hideAfter === '1' ? 'Sembunyikan Tombol' : 'Tampil Tanda Centang';
    }
}

async function quickResetCanvaUser(userId) {
    if (!confirm(`Reset status klaim untuk User ID ${userId}?`)) return;
    const res = await fetchAPI('promo/canva/reset', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ user_id: userId }),
    });
    if (res && res.success) {
        showToast(`✅ Status klaim User ID ${userId} berhasil di-reset!`);
        await loadCanvaPromoSettings();
    } else {
        showToast('Gagal mereset user', 'error');
    }
}

async function resetCanvaUserClaimDash() {
    const input = document.getElementById('canva-dash-reset-userid');
    const userId = input ? input.value.trim() : '';
    if (!userId) {
        showToast('Masukkan User ID Telegram terlebih dahulu', 'error');
        return;
    }
    const res = await fetchAPI('promo/canva/reset', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ user_id: userId }),
    });
    if (res && res.success) {
        showToast(`✅ Status klaim User ID ${userId} berhasil di-reset!`);
        input.value = '';
        await loadCanvaPromoSettings();
    } else {
        showToast(`User ID ${userId} belum klaim atau tidak ditemukan`, 'warning');
    }
}

// ── Promo CapCut Pro Lead Magnet ────────────────────────────

async function loadCapcutPromoSettings() {
    const res = await fetchAPI('promo/capcut');
    if (!res || !res.settings) return;
    const s = res.settings;
    const stats = res.stats || {};
    const totalClaims = stats.total_claims || 0;
    const isEnabled = s.enabled === '1';
    const hideAfter = s.hide_after_claim || '0';
    const promoTitle = (s.title || 'CapCut Pro').trim() || 'CapCut Pro';
    const promoSubtitle = s.subtitle || 'Akses Editing Pro Gratis';
    const actionUrl = s.action_url || 'https://www.capcut.com/';
    const chBtnText = s.channel_btn_text || '';
    const link = s.credentials || s.link || 'tidyfalconma41@capcutz.id|masuk123';
    const btnText = s.btn_text || `🎬 KLAIM ${promoTitle.toUpperCase()} GRATIS`;
    const guide = s.guide || '';

    const titleEl = document.getElementById('capcut-dash-title');
    if (titleEl) titleEl.value = promoTitle;
    const subtitleEl = document.getElementById('capcut-dash-subtitle');
    if (subtitleEl) subtitleEl.value = promoSubtitle;
    const actionUrlEl = document.getElementById('capcut-dash-action-url');
    if (actionUrlEl) actionUrlEl.value = actionUrl;
    const chBtnEl = document.getElementById('capcut-dash-ch-btn');
    if (chBtnEl) chBtnEl.value = chBtnText;

    const dashLinkEl = document.getElementById('capcut-dash-link');
    if (dashLinkEl) dashLinkEl.value = link;

    const dashBtnTextEl = document.getElementById('capcut-dash-btn-text');
    if (dashBtnTextEl) dashBtnTextEl.value = btnText;

    const dashEnabledEl = document.getElementById('capcut-dash-enabled');
    if (dashEnabledEl) dashEnabledEl.checked = isEnabled;

    const quickToggleEl = document.getElementById('capcut-quick-toggle');
    if (quickToggleEl) quickToggleEl.checked = isEnabled;
    const quickLblEl = document.getElementById('capcut-quick-toggle-lbl');
    if (quickLblEl) quickLblEl.textContent = isEnabled ? 'ON' : 'OFF';

    const tabBtnEl = document.getElementById('btn-tab-capcut');
    if (tabBtnEl) tabBtnEl.textContent = isEnabled ? promoTitle : `${promoTitle} (OFF)`;
    const headingEl = document.getElementById('capcut-campaign-heading');
    if (headingEl) headingEl.textContent = `KAMPANYE ${promoTitle.toUpperCase()} GRATIS`;

    const dashHideAfterEl = document.getElementById('capcut-dash-hide-after');
    if (dashHideAfterEl) dashHideAfterEl.value = hideAfter;

    const dashGuideEl = document.getElementById('capcut-dash-guide');
    if (dashGuideEl) dashGuideEl.value = guide;

    const dashTotalEl = document.getElementById('capcut-stat-total');
    if (dashTotalEl) dashTotalEl.textContent = `${totalClaims} Orang`;

    const dashHdrBadge = document.getElementById('capcut-header-badge');
    if (dashHdrBadge) dashHdrBadge.textContent = `${totalClaims} Member Telah Klaim`;

    const dashStatusTextEl = document.getElementById('capcut-stat-status-text');
    if (dashStatusTextEl) {
        dashStatusTextEl.textContent = isEnabled ? 'Aktif Berjalan' : 'Nonaktif (OFF)';
        dashStatusTextEl.style.color = isEnabled ? '#34d399' : '#f87171';
    }

    const dashModeTextEl = document.getElementById('capcut-stat-mode-text');
    if (dashModeTextEl) {
        dashModeTextEl.textContent = hideAfter === '1' ? 'Sembunyikan Tombol' : 'Tampil Tanda Centang';
    }

    window._promo2Cache = { enabled: isEnabled, title: promoTitle, channelBtn: chBtnText };

    const tbody = document.getElementById('capcut-recent-claims-tbody');
    if (tbody) {
        const recent = stats.recent_claims || [];
        if (recent.length === 0) {
            tbody.innerHTML = `<tr><td colspan="4" style="text-align: center; color: var(--text-muted); padding: 20px;">Belum ada member yang mengklaim promo ini.</td></tr>`;
        } else {
            tbody.innerHTML = recent.map(r => {
                const name = r.first_name || r.username || 'User';
                const uname = r.username ? `@${r.username}` : '-';
                const dt = (r.claimed_at || '').substring(0, 16).replace('T', ' ');
                return `<tr>
                    <td><code>${r.user_id}</code></td>
                    <td><b>${escapeHtml(name)}</b> <span style="color: var(--text-muted); font-size: 11px;">(${escapeHtml(uname)})</span></td>
                    <td>${dt}</td>
                    <td><button type="button" class="btn btn-sm btn-secondary" onclick="quickResetCapcutUser('${r.user_id}')" style="padding: 2px 8px; font-size: 11px;">Reset Jatah</button></td>
                </tr>`;
            }).join('');
        }
    }
}

async function quickToggleCapcutPromo(checked) {
    const dashEnabledEl = document.getElementById('capcut-dash-enabled');
    if (dashEnabledEl) dashEnabledEl.checked = !!checked;
    const quickLblEl = document.getElementById('capcut-quick-toggle-lbl');
    if (quickLblEl) quickLblEl.textContent = checked ? 'ON' : 'OFF';
    updateCapcutStatPreviews();
    await saveCapcutPromoSettings();
}

async function saveCapcutPromoSettings() {
    const linkVal = (document.getElementById('capcut-dash-link')?.value || '').trim();
    const promoTitle = (document.getElementById('capcut-dash-title')?.value || 'CapCut Pro').trim() || 'CapCut Pro';
    const promoSubtitle = (document.getElementById('capcut-dash-subtitle')?.value || 'Akses Editing Pro Gratis').trim();
    const actionUrl = (document.getElementById('capcut-dash-action-url')?.value || 'https://www.capcut.com/').trim();
    const chBtnText = (document.getElementById('capcut-dash-ch-btn')?.value || '').trim();
    const isEnabled = document.getElementById('capcut-dash-enabled') ? (document.getElementById('capcut-dash-enabled').checked ? '1' : '0') : '1';
    const hideAfter = document.getElementById('capcut-dash-hide-after')?.value || '0';
    const btnText = (document.getElementById('capcut-dash-btn-text')?.value || `🎬 KLAIM ${promoTitle.toUpperCase()} GRATIS`).trim();
    const guide = (document.getElementById('capcut-dash-guide')?.value || '').trim();

    const payload = {
        enabled: isEnabled,
        title: promoTitle,
        subtitle: promoSubtitle,
        action_url: actionUrl,
        channel_btn_text: chBtnText,
        hide_after_claim: hideAfter,
        btn_text: btnText,
        link: linkVal,
        credentials: linkVal,
        guide: guide,
    };

    const res = await fetchAPI('promo/capcut', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
    });

    if (res && res.success) {
        _cachedBroadcastTemplates = {};
        showToast(`✅ Pengaturan Promo ${promoTitle} berhasil disimpan!`);
        await loadCapcutPromoSettings();
    } else {
        showToast('❌ Gagal menyimpan pengaturan promo', 'error');
    }
}

function testOpenCapcutLink() {
    const actionUrl = document.getElementById('capcut-dash-action-url')?.value?.trim();
    const url = document.getElementById('capcut-dash-link')?.value?.trim();
    if (url && url.startsWith('http')) {
        window.open(url, '_blank');
    } else if (actionUrl && actionUrl.startsWith('http')) {
        window.open(actionUrl, '_blank');
    } else {
        window.open('https://www.capcut.com/', '_blank');
    }
}

function copyCapcutLink() {
    const input = document.getElementById('capcut-dash-link');
    if (input && input.value.trim()) {
        navigator.clipboard.writeText(input.value.trim());
        showToast('🔑 Kredensial / Link Promo berhasil disalin!');
    } else {
        showToast('⚠️ Belum ada kredensial untuk disalin', 'warning');
    }
}

function copyCapcutDeepLink() {
    const input = document.getElementById('capcut-dash-deeplink');
    if (input) {
        navigator.clipboard.writeText(input.value.trim());
        showToast('📋 Link Promosi @heyalkstore_bot berhasil disalin!');
    }
}

function updateCapcutStatPreviews() {
    const isEnabled = !!document.getElementById('capcut-dash-enabled')?.checked;
    const hideAfter = document.getElementById('capcut-dash-hide-after')?.value;
    const promoTitle = (document.getElementById('capcut-dash-title')?.value || 'CapCut Pro').trim() || 'CapCut Pro';

    const quickToggleEl = document.getElementById('capcut-quick-toggle');
    if (quickToggleEl) quickToggleEl.checked = isEnabled;
    const quickLblEl = document.getElementById('capcut-quick-toggle-lbl');
    if (quickLblEl) quickLblEl.textContent = isEnabled ? 'ON' : 'OFF';
    const headingEl = document.getElementById('capcut-campaign-heading');
    if (headingEl) headingEl.textContent = `KAMPANYE ${promoTitle.toUpperCase()} GRATIS`;
    const tabBtnEl = document.getElementById('btn-tab-capcut');
    if (tabBtnEl) tabBtnEl.textContent = isEnabled ? promoTitle : `${promoTitle} (OFF)`;

    const dashStatusTextEl = document.getElementById('capcut-stat-status-text');
    if (dashStatusTextEl) {
        dashStatusTextEl.textContent = isEnabled ? 'Aktif Berjalan' : 'Nonaktif (OFF)';
        dashStatusTextEl.style.color = isEnabled ? '#34d399' : '#f87171';
    }

    const dashModeTextEl = document.getElementById('capcut-stat-mode-text');
    if (dashModeTextEl) {
        dashModeTextEl.textContent = hideAfter === '1' ? 'Sembunyikan Tombol' : 'Tampil Tanda Centang';
    }
}

async function quickResetCapcutUser(userId) {
    if (!confirm(`Reset status klaim CapCut untuk User ID ${userId}?`)) return;
    const res = await fetchAPI('promo/capcut/reset', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ user_id: userId }),
    });
    if (res && res.success) {
        showToast(`✅ Status klaim CapCut User ID ${userId} berhasil di-reset!`);
        await loadCapcutPromoSettings();
    } else {
        showToast('Gagal mereset user', 'error');
    }
}

async function resetCapcutUserClaimDash() {
    const input = document.getElementById('capcut-dash-reset-userid');
    const userId = input ? input.value.trim() : '';
    if (!userId) {
        showToast('Masukkan User ID Telegram terlebih dahulu', 'error');
        return;
    }
    const res = await fetchAPI('promo/capcut/reset', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ user_id: userId }),
    });
    if (res && res.success) {
        showToast(`✅ Status klaim CapCut User ID ${userId} berhasil di-reset!`);
        input.value = '';
        await loadCapcutPromoSettings();
    } else {
        showToast(`User ID ${userId} belum klaim atau tidak ditemukan`, 'warning');
    }
}

// ── 5. Channel Broadcast & Force-Join Studio ─────────────────

let _cachedBroadcastTemplates = {};

async function loadBroadcastSection() {
    const [data, prodData] = await Promise.all([
        fetchAPI('channel/config'),
        fetchAPI('products'),
    ]);

    const cfg = data?.config || {};
    const bots = data?.bots || {};
    const history = data?.history || [];

    const chInput = document.getElementById('broadcast-channel-input');
    if (chInput) chInput.value = cfg.raw_channel && cfg.raw_channel !== 'none' ? cfg.raw_channel : '';

    const titleInput = document.getElementById('ch-title-input');
    if (titleInput) titleInput.value = cfg.channel_title || 'Heyalk Store Information';

    const inviteInput = document.getElementById('ch-invite-link-input');
    if (inviteInput) inviteInput.value = cfg.invite_link || '';

    const fjoinCb = document.getElementById('ch-fjoin-enabled');
    if (fjoinCb) fjoinCb.checked = cfg.enabled !== false;

    const bonusCb = document.getElementById('ch-fjoin-welcome-bonus');
    if (bonusCb) bonusCb.checked = cfg.welcome_bonus !== false;

    const prefSel = document.getElementById('ch-preferred-bot');
    if (prefSel && cfg.preferred_bot) prefSel.value = cfg.preferred_bot;

    const noteInput = document.getElementById('ch-custom-note-id');
    if (noteInput) noteInput.value = cfg.custom_note_id || '';

    // Update KPI cards & 1-click Admin URLs
    const kpiTitle = document.getElementById('ch-kpi-title');
    if (kpiTitle) kpiTitle.textContent = cfg.channel_title || 'Heyalk Store Information';

    const kpiTarget = document.getElementById('ch-kpi-target');
    if (kpiTarget) {
        kpiTarget.textContent = cfg.is_configured
            ? `${cfg.channel_target} (${cfg.invite_link ? 'Invite Siap' : 'Link belum diisi'})`
            : 'Belum terhubung — klik 1-klik +Admin di bawah';
    }

    const kpiFjoin = document.getElementById('ch-kpi-fjoin');
    if (kpiFjoin) {
        if (cfg.enabled) {
            kpiFjoin.innerHTML = cfg.is_configured
                ? '<span class="status-dot-inline ok"></span> Aktif Mengunci Bot'
                : '<span class="status-dot-inline warn"></span> Siap (Menunggu Channel)';
        } else {
            kpiFjoin.innerHTML = '<span class="status-dot-inline off"></span> Nonaktif';
        }
    }

    const kpiVerified = document.getElementById('ch-kpi-verified');
    if (kpiVerified) kpiVerified.textContent = `${cfg.verified_count || 0} Member`;

    const linkStock = document.getElementById('link-admin-stock-bot');
    if (linkStock && bots.stock_admin_url) linkStock.href = bots.stock_admin_url;
    const linkOrder = document.getElementById('link-admin-order-bot');
    if (linkOrder && bots.order_admin_url) linkOrder.href = bots.order_admin_url;

    const badgeStock = document.getElementById('ch-badge-stock-bot');
    if (badgeStock) {
        badgeStock.className = `channel-badge-pill ${bots.stock_online ? 'ok' : 'warn'}`;
        badgeStock.textContent = `${bots.stock_username || '@heyalk_bot'}: ${bots.stock_online ? 'Online' : 'Offline'}`;
    }
    const badgeOrder = document.getElementById('ch-badge-order-bot');
    if (badgeOrder) {
        badgeOrder.className = `channel-badge-pill ${bots.order_online ? 'ok' : 'warn'}`;
        badgeOrder.textContent = `${bots.order_username || '@heyalkstore_bot'}: ${bots.order_online ? 'Online' : 'Offline'}`;
    }

    // Populate Product Deep-Link Dropdown
    const prodSelect = document.getElementById('broadcast-product-select');
    if (prodSelect && Array.isArray(prodData?.products)) {
        const curVal = prodSelect.value;
        const readyList = prodData.products.filter(p => p.enabled);
        prodSelect.innerHTML = `<option value="">-- Pilih Produk (${readyList.length} tersedia) --</option>` +
            readyList.slice(0, 120).map(p =>
                `<option value="${p.id}">${escapeHtml(p.name)} — Stok: ${p.stock} (Rp ${Number(p.our_price_idr || 0).toLocaleString('id-ID')})</option>`
            ).join('');
        if (curVal) prodSelect.value = curVal;
    }

    renderBroadcastHistory(history);
    updateGatePreview();
    updateBroadcastPreview();
}

function copyChannelText(kind) {
    const text = kind === 'title'
        ? 'Heyalk Store Information'
        : '📢 Saluran Resmi Info Restock Akun Premium Real-Time, Flash Sale, & Klaim Promo Gratis (Canva Pro / CapCut Pro) — Belanja otomatis 24/7 di @heyalkstore_bot ⚡';
    if (navigator.clipboard) {
        navigator.clipboard.writeText(text);
        showToast(kind === 'title' ? '📋 Nama Channel disalin!' : '📋 Bio Channel disalin!');
    }
}

async function openBotTokensModal() {
    openModal('modal-bot-tokens');
    await loadBotTokensStatus();
}

async function loadBotTokensStatus() {
    const res = await fetchAPI('system/bot-tokens');
    if (!res) return;
    const sb = res.stock_bot || {};
    const ob = res.order_bot || {};

    const sStatus = document.getElementById('tok-status-stock');
    if (sStatus) {
        sStatus.className = `channel-badge-pill ${sb.online ? 'ok' : (sb.configured ? 'warn' : 'err')}`;
        sStatus.textContent = `${sb.username || '@heyalk_bot'}: ${sb.online ? '🟢 Online' : (sb.configured ? 'Siap (Restart)' : '🔴 Belum Ada Token')}`;
    }
    const sMask = document.getElementById('tok-masked-stock');
    if (sMask) sMask.textContent = sb.masked || '-';

    const oStatus = document.getElementById('tok-status-order');
    if (oStatus) {
        oStatus.className = `channel-badge-pill ${ob.online ? 'ok' : (ob.configured ? 'warn' : 'err')}`;
        oStatus.textContent = `${ob.username || '@heyalkstore_bot'}: ${ob.online ? '🟢 Online' : (ob.configured ? 'Siap (Restart)' : '🔴 Belum Ada Token')}`;
    }
    const oMask = document.getElementById('tok-masked-order');
    if (oMask) oMask.textContent = ob.masked || '-';
}

async function saveBotTokensFromModal() {
    const stockTok = document.getElementById('tok-input-stock')?.value?.trim() || '';
    const orderTok = document.getElementById('tok-input-order')?.value?.trim() || '';
    const btn = document.getElementById('btn-save-bot-tokens');

    if (!stockTok && !orderTok) {
        showToast('⚠️ Masukkan minimal 1 token bot baru dari @BotFather', 'warning');
        return;
    }

    if (btn) {
        btn.disabled = true;
        btn.textContent = '⏳ Memvalidasi Token Telegram...';
    }
    const res = await fetchAPI('system/bot-tokens', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
            stock_bot_token: stockTok,
            order_bot_token: orderTok,
        }),
    });
    if (btn) {
        btn.disabled = false;
        btn.textContent = '💾 Validasi & Aktifkan Bot';
    }

    if (res && res.success) {
        showToast(`✅ ${res.message}`);
        if (document.getElementById('tok-input-stock')) document.getElementById('tok-input-stock').value = '';
        if (document.getElementById('tok-input-order')) document.getElementById('tok-input-order').value = '';
        closeModal('modal-bot-tokens');
        setTimeout(() => {
            loadBroadcastSection();
        }, 3800);
    } else {
        showToast('❌ Token bot gagal divalidasi', 'error');
        if (res?.error) alert(res.error);
    }
}

async function saveChannelGateConfig() {
    const btn = document.getElementById('btn-save-ch-config');
    if (btn) {
        btn.disabled = true;
        btn.textContent = '⏳ Menyimpan...';
    }
    const payload = {
        channel: document.getElementById('broadcast-channel-input')?.value?.trim() || 'none',
        channel_title: document.getElementById('ch-title-input')?.value?.trim() || 'Heyalk Store Information',
        invite_link: document.getElementById('ch-invite-link-input')?.value?.trim() || '',
        enabled: !!document.getElementById('ch-fjoin-enabled')?.checked,
        welcome_bonus: !!document.getElementById('ch-fjoin-welcome-bonus')?.checked,
        preferred_bot: document.getElementById('ch-preferred-bot')?.value || 'stock_bot',
        custom_note_id: document.getElementById('ch-custom-note-id')?.value?.trim() || '',
    };

    const res = await fetchAPI('channel/config', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
    });

    if (btn) {
        btn.disabled = false;
        btn.textContent = '💾 Simpan Konfigurasi Channel & Wajib Join';
    }

    if (res && res.success) {
        const syncedEl = document.getElementById('set-store-channel');
        if (syncedEl) syncedEl.value = payload.channel === 'none' ? '' : payload.channel;
        showToast('✅ Konfigurasi Channel & Wajib Join berhasil disimpan!');
        await loadBroadcastSection();
    } else {
        showToast('❌ Gagal menyimpan konfigurasi channel', 'error');
        if (res?.error) alert(res.error);
    }
}

async function checkChannelBotHealth() {
    const btn = document.getElementById('btn-check-ch-health');
    if (btn) {
        btn.disabled = true;
        btn.textContent = '⏳ Memeriksa...';
    }
    const report = await fetchAPI('channel/health');
    if (btn) {
        btn.disabled = false;
        btn.textContent = '🔍 Cek Kesehatan & Hak Admin';
    }
    if (!report) {
        showToast('❌ Gagal memeriksa koneksi channel', 'error');
        return;
    }

    const sb = report.stock_bot || {};
    const ob = report.order_bot || {};
    const chat = report.chat || {};

    const badgeStock = document.getElementById('ch-badge-stock-bot');
    if (badgeStock) {
        badgeStock.className = `channel-badge-pill ${sb.is_admin ? 'ok' : (sb.online ? 'warn' : 'err')}`;
        badgeStock.textContent = `${sb.username || 'Bot Utama'}: ${sb.is_admin ? 'Admin ✓' : (sb.online ? 'Bukan Admin' : 'Offline')}`;
    }
    const badgeOrder = document.getElementById('ch-badge-order-bot');
    if (badgeOrder) {
        badgeOrder.className = `channel-badge-pill ${ob.is_admin ? 'ok' : (ob.online ? 'warn' : 'err')}`;
        badgeOrder.textContent = `${ob.username || 'Bot Store'}: ${ob.is_admin ? 'Admin ✓' : (ob.online ? 'Bukan Admin' : 'Offline')}`;
    }

    const subEl = document.getElementById('ch-kpi-subscribers');
    if (subEl) subEl.textContent = `Subscriber channel: ${chat.member_count || 0}`;

    const noteEl = document.getElementById('ch-kpi-health-note');
    if (noteEl) {
        noteEl.textContent = (report.warnings && report.warnings.length > 0)
            ? report.warnings[0]
            : 'Semua izin Admin & Force-Join siap 100%!';
    }

    if (chat.invite_link) {
        const invInput = document.getElementById('ch-invite-link-input');
        if (invInput && !invInput.value.trim()) {
            invInput.value = chat.invite_link;
            updateGatePreview();
        }
    }

    if (report.can_force_join && report.can_broadcast) {
        showToast(`✅ Channel "${chat.title}" & Admin Bot sehat 100%!`);
    } else {
        showToast(`⚠️ Cek catatan kesehatan bot (${(report.warnings || []).length} peringatan)`, 'warning');
    }
}

function updateGatePreview() {
    const chTitle = document.getElementById('ch-title-input')?.value?.trim() || 'Heyalk Store Information';
    const isEnabled = !!document.getElementById('ch-fjoin-enabled')?.checked;
    const customNote = document.getElementById('ch-custom-note-id')?.value?.trim() || '';

    const badge = document.getElementById('gate-preview-badge');
    if (badge) {
        badge.textContent = isEnabled ? '🔒 GATE AKTIF' : '⚪ GATE NONAKTIF';
        badge.style.opacity = isEnabled ? '1' : '0.6';
    }

    const joinBtn = document.getElementById('gate-preview-join-btn');
    if (joinBtn) joinBtn.textContent = `📢 Gabung ${chTitle}`;

    const body = document.getElementById('gate-preview-body');
    if (body) {
        body.innerHTML =
            `🔒 <strong>VERIFIKASI WAJIB JOIN CHANNEL TOKO</strong>\n` +
            `━━━━━━━━━━━━━━━━━━━━\n` +
            `Halo <strong>Pembeli</strong>! Sebelum menggunakan layanan <strong>HeyAlk Store</strong>, ` +
            `seluruh pengguna (baru maupun lama) wajib bergabung ke channel resmi kami:\n\n` +
            `📢 <strong>${escapeHtml(chTitle)}</strong>\n\n` +
            `✨ <strong>Keuntungan gabung:</strong>\n` +
            `• 📦 Info restock produk premium & harga termurah real-time\n` +
            `• 🔥 Flash Sale & kode promo spesial\n` +
            `• 🎁 Akses klaim promo gratis (Canva Pro & CapCut Pro)\n` +
            (customNote ? `\n💬 <em>${escapeHtml(customNote)}</em>\n` : '') +
            `━━━━━━━━━━━━━━━━━━━━\n` +
            `👉 Klik <strong>📢 Gabung Channel</strong> lalu klik <strong>✅ Verifikasi</strong>!`;
    }
}

async function applyBroadcastTemplate(type) {
    const input = document.getElementById('broadcast-message-input');
    if (!input) return;

    if (!_cachedBroadcastTemplates[type]) {
        const res = await fetchAPI('broadcast/templates');
        if (res?.templates) _cachedBroadcastTemplates = res.templates;
    }

    if (_cachedBroadcastTemplates[type]) {
        input.value = _cachedBroadcastTemplates[type];
        if (type === 'welcome_pin') {
            const pinCb = document.getElementById('broadcast-pin-checkbox');
            if (pinCb) pinCb.checked = true;
        }
        if (type === 'free_claims' || type === 'stock_live') {
            const ctaSel = document.getElementById('broadcast-cta-mode');
            if (ctaSel) {
                ctaSel.value = 'favorites';
                onBroadcastCtaModeChange();
            }
        }
    } else if (type === 'promo') {
        input.value = `🔥 <b>PROMO SPESIAL HEYALK STORE!</b>\n\nDapatkan harga terbaik untuk langganan AI Tools & Streaming 24/7 ⚡`;
    }
    updateBroadcastPreview();
}

function onBroadcastCtaModeChange() {
    const mode = document.getElementById('broadcast-cta-mode')?.value || 'all_promos';
    const wrap = document.getElementById('broadcast-product-picker-wrap');
    if (wrap) wrap.style.display = mode === 'product' ? 'block' : 'none';
    updateBroadcastPreview();
}

function updateBroadcastPreview() {
    const input = document.getElementById('broadcast-message-input');
    const preview = document.getElementById('tg-preview-body');
    const chTitle = document.getElementById('ch-title-input')?.value?.trim() || 'Heyalk Store Information';
    const titleEl = document.getElementById('tg-preview-channel-title');
    if (titleEl) titleEl.textContent = `📢 ${chTitle}`;

    const pinOn = !!document.getElementById('broadcast-pin-checkbox')?.checked;
    const pinBadge = document.getElementById('tg-preview-pin-badge');
    if (pinBadge) pinBadge.style.display = pinOn ? 'inline-flex' : 'none';

    const imgUrl = document.getElementById('broadcast-image-url')?.value?.trim() || '';
    const imgEl = document.getElementById('tg-preview-img');
    if (imgEl) {
        if (imgUrl && (imgUrl.startsWith('http://') || imgUrl.startsWith('https://'))) {
            imgEl.src = imgUrl;
            imgEl.style.display = 'block';
        } else {
            imgEl.style.display = 'none';
        }
    }

    if (preview) {
        const val = input ? input.value.trim() : '';
        if (!val) {
            preview.textContent = 'Tulis pesan di sebelah kiri atau klik Template Cepat untuk melihat pratinjau live...';
        } else {
            preview.textContent = val.replace(/<[^>]+>/g, '');
        }
    }

    const ctaEl = document.getElementById('tg-preview-cta-buttons');
    const ctaMode = document.getElementById('broadcast-cta-mode')?.value || 'none';
    if (ctaEl) {
        const p2 = window._promo2Cache || { enabled: true, title: 'CapCut Pro', channelBtn: '' };
        const p2Btn = p2.channelBtn || `${p2.title} Gratis`;
        if (ctaMode === 'none') {
            ctaEl.innerHTML = '';
        } else if (ctaMode === 'store_only') {
            ctaEl.innerHTML = `<div class="tg-button">🛍️ Buka Katalog Lengkap</div>`;
        } else if (ctaMode === 'product') {
            const pSel = document.getElementById('broadcast-product-select');
            const pName = pSel && pSel.selectedIndex > 0 ? pSel.options[pSel.selectedIndex].text.split('—')[0].trim() : 'Produk Pilihan';
            ctaEl.innerHTML =
                `<div class="tg-button">⚡ Beli ${escapeHtml(pName)} Sekarang</div>` +
                `<div class="tg-inline-row"><div class="tg-button">⭐ Produk Favorit</div><div class="tg-button">🛍️ Buka Katalog</div></div>`;
        } else if (ctaMode === 'capcut') {
            ctaEl.innerHTML = `<div class="tg-button">${escapeHtml(p2Btn)}</div><div class="tg-button">🛍️ Buka Katalog Lengkap</div>`;
        } else if (ctaMode === 'favorites' || ctaMode === 'all_promos') {
            ctaEl.innerHTML = `<div class="tg-button">⭐ Lihat Produk Favorit</div><div class="tg-button">🛍️ Buka Katalog Lengkap</div>`;
        } else {
            ctaEl.innerHTML = `<div class="tg-button">🛍️ Buka Katalog Lengkap</div><div class="tg-button">⭐ Lihat Produk Favorit</div>`;
        }
    }
}

function renderBroadcastHistory(history) {
    const container = document.getElementById('broadcast-history-list');
    if (!container) return;
    if (!Array.isArray(history) || history.length === 0) {
        container.innerHTML = `<div style="font-size:12px; color:var(--aurora-text-muted); padding:8px 0;">Belum ada riwayat siaran dari Studio.</div>`;
        return;
    }
    container.innerHTML = history.slice(0, 6).map(item => `
        <div class="broadcast-history-item">
            <div style="min-width:0; flex:1;">
                <div style="font-weight:600; color:var(--aurora-text); margin-bottom:2px;">
                    ${escapeHtml(item.channel || '')}
                    ${item.pinned ? '<span class="tg-pin-chip" style="margin-left:6px;">📌 Pinned</span>' : ''}
                    ${item.has_photo ? '<span class="tg-pin-chip" style="margin-left:4px;">🖼️ Banner</span>' : ''}
                </div>
                <div style="color:var(--aurora-text-muted); font-size:12px; overflow:hidden; text-overflow:ellipsis;">${escapeHtml(item.snippet || '')}</div>
            </div>
            <div style="text-align:right; flex-shrink:0; font-size:11px; color:var(--aurora-text-muted);">
                <div>${escapeHtml(item.time || '')}</div>
                <div>${escapeHtml(item.bot_used || '')}</div>
            </div>
        </div>
    `).join('');
}

async function testBroadcastChannel() {
    const channel = document.getElementById('broadcast-channel-input')?.value?.trim() || '';
    const preferred_bot = document.getElementById('ch-preferred-bot')?.value || 'stock_bot';
    const btn = document.getElementById('btn-test-channel');

    if (!channel) {
        showToast('⚠️ Masukkan username (@channel) atau ID numeric channel (-100...)!', 'error');
        return;
    }

    if (btn) {
        btn.disabled = true;
        btn.textContent = '⏳ Mengetes...';
    }

    const res = await fetchAPI('broadcast/test', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ channel, preferred_bot }),
    });

    if (btn) {
        btn.disabled = false;
        btn.textContent = '⚡ Tes Kirim';
    }

    if (res && res.success) {
        showToast(`✅ ${res.message || 'Sambungan Sukses!'}`);
        if (res.history) renderBroadcastHistory(res.history);
    } else {
        showToast('❌ Gagal tersambung ke channel', 'error');
        if (res?.error) alert(res.error);
    }
}

async function sendAutoStockBroadcastNow() {
    const channel = document.getElementById('broadcast-channel-input')?.value?.trim() || '';
    const preferred_bot = document.getElementById('ch-preferred-bot')?.value || 'stock_bot';
    const pin_message = !!document.getElementById('broadcast-pin-checkbox')?.checked;
    const btn = document.getElementById('btn-auto-stock-bc');

    if (btn) {
        btn.disabled = true;
        btn.textContent = '⏳ Mengirim Stok Ready...';
    }
    const res = await fetchAPI('broadcast/auto-stock', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ channel, preferred_bot, pin_message }),
    });
    if (btn) {
        btn.disabled = false;
        btn.textContent = '📦 1-Klik Siarkan Stok Ready & Promo';
    }

    if (res && res.success) {
        showToast(`🎉 ${res.message}`);
        if (res.history) renderBroadcastHistory(res.history);
    } else {
        showToast('❌ Gagal mengirim daftar stok', 'error');
        if (res?.error) alert(res.error);
    }
}

async function sendWelcomePinBroadcastNow() {
    const channel = document.getElementById('broadcast-channel-input')?.value?.trim() || '';
    const preferred_bot = document.getElementById('ch-preferred-bot')?.value || 'stock_bot';
    const btn = document.getElementById('btn-send-welcome-pin');

    if (btn) {
        btn.disabled = true;
        btn.textContent = '⏳ Mengirim & Pin...';
    }
    const res = await fetchAPI('broadcast/welcome-pin', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ channel, preferred_bot }),
    });
    if (btn) {
        btn.disabled = false;
        btn.textContent = '📌 Post & Pin Sambutan';
    }

    if (res && res.success) {
        showToast(`📌 ${res.message}`);
        if (res.history) renderBroadcastHistory(res.history);
    } else {
        showToast('❌ Gagal memposting sambutan channel', 'error');
        if (res?.error) alert(res.error);
    }
}

async function sendBroadcastNow() {
    const channel = document.getElementById('broadcast-channel-input')?.value?.trim() || '';
    const message = document.getElementById('broadcast-message-input')?.value?.trim() || '';
    const image_url = document.getElementById('broadcast-image-url')?.value?.trim() || '';
    const cta_mode = document.getElementById('broadcast-cta-mode')?.value || 'none';
    const product_id = document.getElementById('broadcast-product-select')?.value || '';
    const pin_message = !!document.getElementById('broadcast-pin-checkbox')?.checked;
    const wrap_header = !!document.getElementById('broadcast-wrap-header-checkbox')?.checked;
    const preferred_bot = document.getElementById('ch-preferred-bot')?.value || 'stock_bot';
    const btn = document.getElementById('btn-send-broadcast');

    if (!message && !image_url) {
        showToast('⚠️ Tuliskan teks pesan atau masukkan URL gambar yang ingin disiarkan!', 'error');
        return;
    }

    if (btn) {
        btn.disabled = true;
        btn.textContent = '⏳ Mengirimkan siaran...';
    }

    const res = await fetchAPI('broadcast', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
            channel,
            message,
            image_url,
            cta_mode,
            product_id: product_id || null,
            pin_message,
            wrap_header,
            preferred_bot,
        }),
    });

    if (btn) {
        btn.disabled = false;
        btn.textContent = '🚀 Siarkan ke Channel Sekarang';
    }

    if (res && res.success) {
        showToast(`🎉 ${res.message}`);
        document.getElementById('broadcast-message-input').value = '';
        if (res.history) renderBroadcastHistory(res.history);
        updateBroadcastPreview();
    } else {
        showToast('❌ Gagal menyiarkan pesan', 'error');
        if (res?.error) alert(res.error);
    }
}

// ── 6. Sync All & Key Management ────────────────────────────

async function syncAllSuppliers() {
    const icon = document.getElementById('sync-icon');
    if (icon) icon.classList.add('spinning');
    showToast('🔄 Menjalankan sinkronisasi 5 Multi-Supplier (DigitalCore, Prime Digital, Blaze OTT, Nexvora, Nanolaroma)...');

    const res = await fetchAPI('sync/all', { method: 'POST' });

    if (icon) icon.classList.remove('spinning');

    if (res && res.success) {
        const newMsg = res.new_products_count > 0 ? ` (${res.new_products_count} produk baru masuk ke Slot #1!)` : '';
        showToast(`✅ Sinkron 5 Supplier Selesai: ${res.total_synced} produk dicek${newMsg}!`);
        await loadOverview();
        await loadProducts();
        await loadSuppliers();
    } else {
        showToast('❌ Sinkronisasi gagal', 'error');
    }
}

async function syncDigitalCore() {
    showToast('⚡ Sinkronisasi DigitalCore...');
    const res = await fetchAPI('sync/digitalcore', { method: 'POST' });
    if (res && res.success) {
        showToast(`✅ DigitalCore: ${res.synced_products} produk ($${(res.balance || 0).toFixed(2)})`);
        await loadOverview();
        await loadProducts();
    } else {
        showToast(`❌ DigitalCore sync error: ${res?.error}`, 'error');
    }
}

async function syncPrimeDigital() {
    showToast('💎 Sinkronisasi Prime Digital AI...');
    const res = await fetchAPI('sync/prime', { method: 'POST' });
    if (res && res.success) {
        showToast(`✅ Prime Digital: ${res.synced_products} produk ($${(res.balance || 0).toFixed(2)})`);
        await loadOverview();
        await loadProducts();
    } else {
        showToast(`❌ Prime Digital sync error: ${res?.error}`, 'error');
    }
}

function openKeyModal() {
    openModal('modal-key');
    loadCanvaPromoSettings();
}

async function saveDigitalCoreKey() {
    const key = document.getElementById('input-api-key-dc').value.trim();
    if (!key) {
        showToast('⚠️ Masukkan API Key DigitalCore', 'error');
        return;
    }
    const btn = document.getElementById('btn-save-key-dc');
    if (btn) btn.disabled = true;

    const res = await fetchAPI('settings/digitalcore_key', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ api_key: key })
    });

    if (btn) btn.disabled = false;
    if (res && res.success) {
        showToast(res.msg || '✅ Key DigitalCore berhasil disimpan!');
        await loadOverview();
    } else {
        showToast(`❌ Gagal: ${res?.error}`, 'error');
    }
}

async function savePrimeKey() {
    const key = document.getElementById('input-api-key-prime').value.trim();
    if (!key) {
        showToast('⚠️ Masukkan API Key Prime Digital (psk_...)', 'error');
        return;
    }
    const btn = document.getElementById('btn-save-key-prime');
    if (btn) btn.disabled = true;

    const res = await fetchAPI('settings/prime_key', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ api_key: key })
    });

    if (btn) btn.disabled = false;
    if (res && res.success) {
        showToast(res.msg || '✅ Key Prime Digital berhasil disimpan!');
        await loadOverview();
    } else {
        showToast(`❌ Gagal: ${res?.error}`, 'error');
    }
}

// ── 7. Orders & Analytics ───────────────────────────────────

const STATUS_LABELS = {
    pending: { text: '🟡 Menunggu Bayar', badge: 'badge-pending', color: '#eab308' },
    awaiting_verification: { text: '⏳ Verifikasi Admin', badge: 'badge-warning', color: '#f97316' },
    processing: { text: '🔄 Diproses Supplier', badge: 'badge-info', color: '#38bdf8' },
    pending_supplier_balance: { text: '⌛ Antrian Modal', badge: 'badge-danger', color: '#ef4444' },
    delivered: { text: '🟢 Selesai / Terkirim', badge: 'badge-success', color: '#10b981' },
    paid: { text: '🟢 Terbayar', badge: 'badge-success', color: '#10b981' },
    cancelled: { text: '🔴 Dibatalkan', badge: 'badge-secondary', color: '#64748b' },
    refunded: { text: '🔵 Dikembalikan', badge: 'badge-secondary', color: '#64748b' },
    failed: { text: '⚠️ Gagal', badge: 'badge-danger', color: '#ef4444' },
};

function escapeAttr(str) {
    if (!str) return '';
    return String(str)
        .replace(/&/g, '&amp;')
        .replace(/'/g, '&#39;')
        .replace(/"/g, '&quot;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;');
}

async function loadOrders() {
    const orders = await fetchAPI('orders?limit=50');
    if (!orders) return;
    cachedOrders = orders;
    renderOrdersTable(orders);
}

let currentOrderStatusFilter = 'all';

function filterOrdersByStatus(status) {
    currentOrderStatusFilter = status;
    document.querySelectorAll('.ord-filter-chip').forEach(c => c.classList.remove('active'));
    const targetChip = document.getElementById(`chip-filter-${status}`);
    if (targetChip) targetChip.classList.add('active');

    if (!cachedOrders || cachedOrders.length === 0) return;
    if (status === 'all') {
        renderOrdersTable(cachedOrders);
    } else if (status === 'pending') {
        const f = cachedOrders.filter(o => ['pending', 'awaiting_verification', 'pending_supplier_balance'].includes(o.status));
        renderOrdersTable(f);
    } else if (status === 'delivered') {
        const f = cachedOrders.filter(o => ['delivered', 'paid'].includes(o.status));
        renderOrdersTable(f);
    } else if (status === 'failed') {
        const f = cachedOrders.filter(o => ['cancelled', 'refunded', 'failed'].includes(o.status));
        renderOrdersTable(f);
    }
}

function renderOrdersTable(orders) {
    const tbody = document.getElementById('all-orders-table');
    if (!tbody) return;

    // Update filter pill counts from cachedOrders
    if (cachedOrders && cachedOrders.length > 0) {
        const countAll = cachedOrders.length;
        const countPending = cachedOrders.filter(o => ['pending', 'awaiting_verification', 'pending_supplier_balance'].includes(o.status)).length;
        const countDelivered = cachedOrders.filter(o => ['delivered', 'paid'].includes(o.status)).length;
        const countFailed = cachedOrders.filter(o => ['cancelled', 'refunded', 'failed'].includes(o.status)).length;

        const elBadge = document.getElementById('orders-total-badge');
        if (elBadge) elBadge.textContent = `${countAll} Pesanan`;

        const elCountAll = document.getElementById('count-all-orders');
        const elCountPending = document.getElementById('count-pending-orders');
        const elCountDelivered = document.getElementById('count-delivered-orders');
        const elCountFailed = document.getElementById('count-failed-orders');
        if (elCountAll) elCountAll.textContent = countAll;
        if (elCountPending) elCountPending.textContent = countPending;
        if (elCountDelivered) elCountDelivered.textContent = countDelivered;
        if (elCountFailed) elCountFailed.textContent = countFailed;
    }

    if (!orders || orders.length === 0) {
        tbody.innerHTML = '<tr><td colspan="9" style="text-align: center; padding: 24px; color: var(--text-muted);">Belum ada riwayat pesanan yang cocok.</td></tr>';
        return;
    }

    tbody.innerHTML = orders.map(o => {
        const st = STATUS_LABELS[o.status] || { text: o.status, badge: 'badge-secondary', color: 'var(--text-muted)' };
        const canVerify = ['awaiting_verification', 'pending', 'pending_supplier_balance'].includes(o.status);

        let actionHtml = '';
        if (canVerify) {
            actionHtml = `<div style="display: grid; grid-template-columns: repeat(2, max-content); gap: 6px; align-items: center;">
                 <button class="btn btn-sm btn-accent" style="padding: 4px 10px; font-size: 11px; white-space: nowrap;" onclick="verifyOrder(${o.id})" title="Auto-beli dari supplier">⚡ Auto-Beli</button>
                 <button class="btn btn-sm" style="padding: 4px 10px; font-size: 11px; background: #2563eb; color: white; white-space: nowrap;" onclick="openManualFulfillModal(${o.id}, '${escapeAttr(o.product_name)}')" title="Kirim kredensial akun manual">🔑 Kirim Manual</button>
                 <button class="btn btn-sm" style="padding: 4px 10px; font-size: 11px; background: #7c3aed; color: white; white-space: nowrap;" onclick="fulfillTestOrder(${o.id})" title="Selesaikan instan dengan kredensial uji coba (Test Demo)">🧪 Test Fulfill</button>
                 <button class="btn btn-sm btn-secondary" style="padding: 4px 10px; font-size: 11px; white-space: nowrap;" onclick="rejectOrder(${o.id})" title="Tolak / batalkan pesanan">❌ Tolak</button>
               </div>`;
        } else if (o.status === 'delivered') {
            actionHtml = `<div style="display: flex; gap: 6px; align-items: center; flex-wrap: nowrap;">
                 <button class="btn btn-sm btn-delivered-file" style="padding: 4px 10px; font-size: 11px; background: rgba(16, 185, 129, 0.16); color: #34d399; border: 1px solid rgba(52, 211, 153, 0.35); font-weight: 600; border-radius: 6px; cursor: pointer; display: inline-flex; align-items: center; gap: 4px; white-space: nowrap;" onclick="openOrderFileModal(${o.id})" title="Lihat detail pesanan & file .txt yang terkirim secara real ke pembeli">📄 File Terkirim</button>
                 <button class="btn btn-sm" style="padding: 4px 10px; font-size: 11px; background: rgba(59, 130, 246, 0.2); color: #60a5fa; border: 1px solid rgba(96, 165, 250, 0.4); font-weight: 600; border-radius: 6px; cursor: pointer; white-space: nowrap;" onclick="openManualFulfillModal(${o.id}, '${escapeAttr(o.product_name)}', true)" title="Ganti akun / kirim kredensial baru (klaim garansi)">🔄 Ganti Akun</button>
               </div>`;
        } else {
            actionHtml = `<span style="color: var(--text-muted); font-size: 11px;">—</span>`;
        }

        const rate = currentUsdRate || 16300;
        const ourIdr = Math.round((o.our_price || 0) * rate);
        const supIdr = Math.round((o.supplier_price || 0) * rate);
        const profitIdr = Math.round((o.profit || 0) * rate);
        const profitClass = (o.profit || 0) > 0 ? 'text-green' : ((o.profit || 0) < 0 ? 'text-red' : '');
        const profitSign = (o.profit || 0) > 0 ? '+' : '';

        return `
        <tr id="order-row-${o.id}">
            <td><b>#ORD-${String(o.id).padStart(6, '0')}</b></td>
            <td>@${o.customer_username || 'ID:' + o.customer_id}</td>
            <td>
                <div style="font-weight: 600; font-size: 12.5px;">${(o.product_id === 0 || o.supplier_id === 'topup' || !o.product_name || o.product_name === '#0') ? '💳 Top-Up Saldo Dompet' : (o.product_emoji || '📦') + ' ' + (o.product_name || ('#' + o.product_id))}</div>
                <div style="font-size: 10px; color: var(--text-muted);">Metode: ${o.payment_method || 'manual'}</div>
            </td>
            <td>
                <div style="font-weight: 600;">$${(o.our_price || 0).toFixed(2)}</div>
                <div style="font-size: 10.5px; color: var(--text-muted);">~Rp ${ourIdr.toLocaleString('id-ID')}</div>
            </td>
            <td>
                <div>$${(o.supplier_price || 0).toFixed(2)}</div>
                <div style="font-size: 10.5px; color: var(--text-muted);">~Rp ${supIdr.toLocaleString('id-ID')}</div>
            </td>
            <td class="${profitClass}">
                <div style="font-weight: 600;">${profitSign}$${(o.profit || 0).toFixed(2)}</div>
                <div style="font-size: 10.5px; opacity: 0.85;">${profitSign}Rp ${profitIdr.toLocaleString('id-ID')}</div>
            </td>
            <td><span class="badge ${st.badge}" style="color: ${st.color}; font-weight: 600; white-space: nowrap;">${st.text}</span></td>
            <td style="font-size: 11px; color: var(--text-secondary); white-space: nowrap;">${o.created_at || 'N/A'}</td>
            <td>${actionHtml}</td>
        </tr>
        `;
    }).join('');
}

function filterOrdersTable(query) {
    const q = (query || '').toLowerCase().trim();
    if (!cachedOrders || cachedOrders.length === 0) return;
    if (!q) {
        renderOrdersTable(cachedOrders);
        return;
    }
    const filtered = cachedOrders.filter(o => {
        const ordId = ('ord-' + String(o.id)).toLowerCase();
        const numId = String(o.id);
        const buyer = (o.customer_username || '').toLowerCase();
        const buyerId = String(o.customer_id || '');
        const prod = (o.product_name || '').toLowerCase();
        const method = (o.payment_method || '').toLowerCase();
        const status = (o.status || '').toLowerCase();
        return ordId.includes(q) || numId.includes(q) || buyer.includes(q) || buyerId.includes(q) || prod.includes(q) || method.includes(q) || status.includes(q);
    });
    renderOrdersTable(filtered);
}

async function verifyOrder(orderId) {
    if (!confirm(`Verifikasi pembayaran untuk pesanan #ORD-${String(orderId).padStart(6, '0')} dan kirim kredensial akun otomatis ke pembeli?`)) {
        return;
    }
    showToast(`⏳ Memverifikasi pesanan #ORD-${String(orderId).padStart(6, '0')}...`);
    const res = await fetchAPI(`order/${orderId}/verify`, { method: 'POST' });
    if (res && res.success) {
        showToast(`🎉 Pesanan #ORD-${String(orderId).padStart(6, '0')} berhasil diverifikasi dan kredensial terkirim ke pembeli!`);
        await loadOrders();
        await loadOverview();
    } else if (res && res.reason === 'insufficient_balance') {
        const useManual = confirm(`⚠️ MODAL SUPPLIER TIDAK MENCUKUPI!\n\nPesanan #ORD-${String(orderId).padStart(6, '0')} ditahan karena modal pada supplier ${res.supplier_name} kurang ($${res.current_balance.toFixed(2)} / butuh $${res.needed_balance.toFixed(2)}).\n\nApakah Anda ingin mengirim kredensial akun manual ke pembeli sekarang?`);
        if (useManual) {
            openManualFulfillModal(orderId, 'Produk #' + orderId);
        }
        await loadOrders();
    } else {
        showToast(`❌ Gagal verifikasi: ${res?.error || res?.reason || 'Error'}`, 'error');
        await loadOrders();
    }
}

async function rejectOrder(orderId) {
    if (!confirm(`Batalkan dan tolak pembayaran pesanan #ORD-${String(orderId).padStart(6, '0')}?`)) {
        return;
    }
    const res = await fetchAPI(`order/${orderId}/reject`, { method: 'POST' });
    if (res && res.success) {
        showToast(`Pesanan #ORD-${String(orderId).padStart(6, '0')} telah dibatalkan.`);
        await loadOrders();
    } else {
        showToast(`❌ Gagal: ${res?.error || 'Error'}`, 'error');
    }
}

// ── Manual & Test Fulfillment Modal Handlers ────────────────

let currentFulfillOrderId = 0;
let currentFulfillProductName = '';
let currentFulfillIsReplacement = false;

function openManualFulfillModal(orderId, prodName, isReplacement = false) {
    currentFulfillOrderId = orderId;
    currentFulfillProductName = prodName || '';
    currentFulfillIsReplacement = isReplacement;

    const idInput = document.getElementById('fulfill-order-id');
    const idLabel = document.getElementById('fulfill-order-id-label');
    const prodLabel = document.getElementById('fulfill-product-label');
    const credInput = document.getElementById('fulfill-credentials-input');
    const titleEl = document.getElementById('fulfill-modal-title');

    if (idInput) idInput.value = orderId;
    if (idLabel) idLabel.textContent = `#ORD-${String(orderId).padStart(6, '0')}`;
    if (prodLabel) prodLabel.textContent = (prodName || 'Produk') + (isReplacement ? ' (PENGGANTIAN GARANSI)' : '');
    if (credInput) credInput.value = '';
    if (titleEl) {
        titleEl.textContent = isReplacement ? '🔄 Ganti Akun / Klaim Garansi' : '🔑 Kirim Kredensial Akun Manual';
    }

    const modal = document.getElementById('modal-manual-fulfillment');
    if (modal) modal.classList.add('active');
}

function openManualFulfillFromViewModal() {
    if (!currentOrderFileData) return;
    const ordId = currentOrderFileData.order_id;
    const prodName = currentOrderFileData.product_name || `Pesanan #${ordId}`;
    closeModal('modal-view-delivered');
    openManualFulfillModal(ordId, prodName, true);
}

function closeManualFulfillModal() {
    const modal = document.getElementById('modal-manual-fulfillment');
    if (modal) modal.classList.remove('active');
}

function autoGenerateFulfillCredentials() {
    const input = document.getElementById('fulfill-credentials-input');
    if (input) {
        input.value = '';
        input.placeholder = 'Tempel data akun / license key asli di sini (tanpa tambahan teks palsu)...';
        input.focus();
    }
    showToast('ℹ️ Silakan tempel key/akun asli langsung di kolom input.');
}

async function submitManualFulfillment() {
    const orderId = currentFulfillOrderId;
    const credInput = document.getElementById('fulfill-credentials-input');
    const text = credInput ? credInput.value.trim() : '';

    if (!text) {
        showToast('⚠️ Masukkan kredensial akun / lisensi yang akan dikirim!', 'error');
        return;
    }

    showToast(`⏳ Mengirim kredensial ke pembeli pesanan #ORD-${String(orderId).padStart(6, '0')}...`);
    const res = await fetchAPI(`order/${orderId}/fulfill-manual`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
            delivery_data: text,
            is_replacement: currentFulfillIsReplacement,
            admin_note: 'Web Dashboard'
        }),
    });

    if (res && res.success) {
        closeManualFulfillModal();
        const successMsg = currentFulfillIsReplacement
            ? `🎉 Akun pengganti garansi berhasil dikirim ke pembeli pesanan #ORD-${String(orderId).padStart(6, '0')}!`
            : `🎉 Kredensial berhasil dikirim ke pembeli! Pesanan #ORD-${String(orderId).padStart(6, '0')} selesai.`;
        showToast(successMsg);
        await loadOrders();
        await loadOverview();
    } else {
        showToast(`❌ Gagal mengirim: ${res?.error || res?.message || res?.reason || 'Error'}`, 'error');
    }
}

async function fulfillTestOrder(orderId) {
    if (!confirm(`Selesaikan pesanan #ORD-${String(orderId).padStart(6, '0')} dengan kredensial uji coba (Test Fulfill)?\n\nKredensial simulasi resmi akan langsung dikirim ke chat Telegram pembeli.`)) {
        return;
    }

    showToast(`🧪 Menjalankan simulasi penyelesaian pesanan #ORD-${String(orderId).padStart(6, '0')}...`);
    const res = await fetchAPI(`order/${orderId}/fulfill-test`, { method: 'POST' });

    if (res && res.success) {
        showToast(`🎉 [TEST SUCCESS] Pesanan #ORD-${String(orderId).padStart(6, '0')} selesai dan kredensial terkirim ke pembeli!`);
        await loadOrders();
        await loadOverview();
    } else {
        showToast(`❌ Gagal: ${res?.error || res?.reason || 'Error'}`, 'error');
    }
}

let currentOrderFileData = null;

async function openOrderFileModal(orderId) {
    const modal = document.getElementById('modal-view-delivered');
    if (modal) modal.classList.add('active');

    const label = document.getElementById('view-delivered-id-label');
    if (label) label.textContent = `Memuat detail file #ORD-${String(orderId).padStart(6, '0')}...`;

    const custPre = document.getElementById('view-delivered-customer-file');
    const admPre = document.getElementById('view-delivered-admin-file');
    const credPre = document.getElementById('view-delivered-content');
    const specDiv = document.getElementById('view-delivered-supplier-spec');

    if (custPre) custPre.textContent = 'Memuat dokumen .txt pesanan dari server...';
    if (admPre) admPre.textContent = 'Memuat rekap audit admin...';
    if (credPre) credPre.textContent = 'Memuat data kredensial...';

    // Default to customer tab
    switchOrderFileTab('customer');

    try {
        const data = await fetchAPI(`order/${orderId}/file`);
        if (!data || !data.success) {
            if (custPre) custPre.textContent = `Gagal memuat file pesanan: ${data?.error || 'Tidak ditemukan'}`;
            return;
        }

        currentOrderFileData = data;

        if (label) {
            label.innerHTML = `<b>${data.order_code}</b> • Pembeli: <b>@${escapeHtml(data.customer_username || 'Pelanggan')}</b> • Waktu: ${data.created_at || 'Selesai'}`;
        }

        // Meta Box
        const elProd = document.getElementById('vd-meta-prod');
        const elBuyer = document.getElementById('vd-meta-buyer');
        const elMethod = document.getElementById('vd-meta-method');
        const elPrice = document.getElementById('vd-meta-price');
        const elCost = document.getElementById('vd-meta-cost');
        const elProfit = document.getElementById('vd-meta-profit');

        if (elProd) elProd.textContent = `${data.product_emoji || '📦'} ${data.product_name}`;
        if (elBuyer) elBuyer.textContent = `@${data.customer_username || 'N/A'}`;
        if (elMethod) elMethod.textContent = (data.payment_method || 'manual').toUpperCase();
        if (elPrice) elPrice.textContent = `$${Number(data.our_price || 0).toFixed(2)}`;
        if (elCost) elCost.textContent = `$${Number(data.supplier_price || 0).toFixed(2)}`;
        if (elProfit) elProfit.textContent = `+$${Number(data.profit || 0).toFixed(2)}`;

        // Pre texts
        if (custPre) custPre.textContent = data.customer_file_text || '(File kosong)';
        if (admPre) admPre.textContent = data.admin_file_text || '(File kosong)';
        if (credPre) credPre.textContent = data.delivery_data || '(Tidak ada data kredensial)';
        if (specDiv) specDiv.textContent = data.supplier_description || '(Tidak ada detail spesifikasi dari supplier)';
    } catch (err) {
        console.error('Error fetching order file:', err);
        if (custPre) custPre.textContent = `Gagal memuat file: ${err.message}`;
    }
}

function viewDeliveredAccount(orderId, deliveryData) {
    // Backward compatibility for any external triggers
    openOrderFileModal(orderId);
}

function closeViewDeliveredModal() {
    const modal = document.getElementById('modal-view-delivered');
    if (modal) modal.classList.remove('active');
}

function switchOrderFileTab(tab) {
    const paneCust = document.getElementById('tab-pane-cust-file');
    const paneAdm = document.getElementById('tab-pane-adm-file');
    const paneGuide = document.getElementById('tab-pane-guide-info');

    const btnCust = document.getElementById('tab-btn-cust-file');
    const btnAdm = document.getElementById('tab-btn-adm-file');
    const btnGuide = document.getElementById('tab-btn-guide-info');

    if (!paneCust || !paneAdm || !paneGuide) return;

    paneCust.style.display = 'none';
    paneAdm.style.display = 'none';
    paneGuide.style.display = 'none';

    [btnCust, btnAdm, btnGuide].forEach(b => {
        if (!b) return;
        b.style.background = 'rgba(255, 255, 255, 0.05)';
        b.style.color = 'var(--text-secondary)';
        b.style.borderBottom = '2px solid transparent';
    });

    if (tab === 'customer') {
        paneCust.style.display = 'block';
        if (btnCust) {
            btnCust.style.background = 'rgba(16, 185, 129, 0.18)';
            btnCust.style.color = '#34d399';
            btnCust.style.borderBottom = '2px solid #34d399';
        }
    } else if (tab === 'admin') {
        paneAdm.style.display = 'block';
        if (btnAdm) {
            btnAdm.style.background = 'rgba(59, 130, 246, 0.18)';
            btnAdm.style.color = '#60a5fa';
            btnAdm.style.borderBottom = '2px solid #60a5fa';
        }
    } else if (tab === 'guide') {
        paneGuide.style.display = 'block';
        if (btnGuide) {
            btnGuide.style.background = 'rgba(245, 158, 11, 0.18)';
            btnGuide.style.color = '#fbbf24';
            btnGuide.style.borderBottom = '2px solid #fbbf24';
        }
    }
}

function copyToClipboardGeneric(text, btnElement, successMsg = 'Tersalin!') {
    if (!text) {
        showToast('⚠️ Tidak ada teks untuk disalin', 'warning');
        return;
    }
    if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(() => {
            showToast(`✅ ${successMsg}`, 'success');
            if (btnElement) {
                const orig = btnElement.innerHTML;
                btnElement.innerHTML = `✅ ${successMsg}`;
                setTimeout(() => { btnElement.innerHTML = orig; }, 2000);
            }
        }).catch(() => fallbackCopyText(text, btnElement, successMsg));
    } else {
        fallbackCopyText(text, btnElement, successMsg);
    }
}

function fallbackCopyText(text, btnElement, successMsg) {
    const ta = document.createElement('textarea');
    ta.value = text;
    ta.style.position = 'fixed';
    ta.style.opacity = '0';
    document.body.appendChild(ta);
    ta.select();
    try {
        document.execCommand('copy');
        showToast(`✅ ${successMsg}`, 'success');
        if (btnElement) {
            const orig = btnElement.innerHTML;
            btnElement.innerHTML = `✅ ${successMsg}`;
            setTimeout(() => { btnElement.innerHTML = orig; }, 2000);
        }
    } catch (e) {
        showToast('❌ Gagal menyalin teks', 'error');
    }
    document.body.removeChild(ta);
}

function copyCustomerFileText() {
    if (!currentOrderFileData || !currentOrderFileData.customer_file_text) {
        showToast('⚠️ File pembeli belum tersedia', 'warning');
        return;
    }
    const btn = document.getElementById('copy-cust-btn-text');
    copyToClipboardGeneric(currentOrderFileData.customer_file_text, btn, 'File .txt Pembeli Tersalin!');
}

function copyAdminFileText() {
    if (!currentOrderFileData || !currentOrderFileData.admin_file_text) {
        showToast('⚠️ Rekap admin belum tersedia', 'warning');
        return;
    }
    const btn = document.getElementById('copy-adm-btn-text');
    copyToClipboardGeneric(currentOrderFileData.admin_file_text, btn, 'Rekap Admin Tersalin!');
}

function copyRawCredentialsOnly() {
    if (!currentOrderFileData || !currentOrderFileData.delivery_data) {
        showToast('⚠️ Kredensial tidak ditemukan', 'warning');
        return;
    }
    copyToClipboardGeneric(currentOrderFileData.delivery_data, null, 'Kredensial Akun Tersalin!');
}

function triggerBrowserDownload(filename, content) {
    if (!content) {
        showToast('⚠️ Konten file kosong', 'warning');
        return;
    }
    const blob = new Blob([content], { type: 'text/plain;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename || 'order_file.txt';
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
    showToast(`⬇️ Mengunduh ${a.download}`, 'success');
}

function downloadCustomerFile() {
    if (!currentOrderFileData || !currentOrderFileData.customer_file_text) {
        showToast('⚠️ File pembeli belum dimuat', 'warning');
        return;
    }
    triggerBrowserDownload(
        currentOrderFileData.customer_filename || `HeyAlkStore_ORD-${currentOrderFileData.order_id}.txt`,
        currentOrderFileData.customer_file_text
    );
}

function downloadAdminFile() {
    if (!currentOrderFileData || !currentOrderFileData.admin_file_text) {
        showToast('⚠️ Rekap admin belum dimuat', 'warning');
        return;
    }
    triggerBrowserDownload(
        currentOrderFileData.admin_filename || `order_${currentOrderFileData.order_id}_admin.txt`,
        currentOrderFileData.admin_file_text
    );
}

// Old loadAnalytics removed — replaced by Chart.js-powered version below


async function loadOrchestrator() {
    const [report, advice] = await Promise.all([
        fetchAPI('report'),
        fetchAPI('balance-advice'),
    ]);
    
    if (report) {
        const container = document.getElementById('orchestrator-content');
        if (container) {
            let html = `
                <div style="display: flex; gap: 14px; margin-bottom: 16px; flex-wrap: wrap;">
                    <span class="badge badge-accent">Pendapatan: $${(report.total_revenue || 0).toFixed(2)}</span>
                    <span class="badge badge-success">Profit: +$${(report.total_profit || 0).toFixed(2)}</span>
                </div>
            `;
            if (report.low_stock_alerts?.length) {
                const zeroStock = report.low_stock_alerts.filter(a => a.stock <= 0);
                const lowStock = report.low_stock_alerts.filter(a => a.stock > 0);

                html += `
                    <div style="margin: 18px 0 12px; display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 8px;">
                        <div style="display: flex; align-items: center; gap: 8px;">
                            <span style="font-size: 16px;">⚠️</span>
                            <h3 style="margin: 0; font-size: 15px; font-weight: 700; color: #f87171;">Peringatan Stok Rendah (${report.low_stock_alerts.length} Produk)</h3>
                        </div>
                        <div style="display: flex; gap: 6px; flex-wrap: wrap;">
                            <span class="badge badge-danger" style="font-size: 11px;">🔴 Habis: ${zeroStock.length} produk</span>
                            <span class="badge badge-warning" style="font-size: 11px;">🟡 Menipis: ${lowStock.length} produk</span>
                        </div>
                    </div>
                    <div class="low-stock-grid-container" style="max-height: 400px; overflow-y: auto; padding-right: 4px;">
                        <div style="display: grid; grid-template-columns: repeat(auto-fill, minmax(280px, 1fr)); gap: 10px;">
                `;

                report.low_stock_alerts.forEach(a => {
                    const isZero = a.stock <= 0;
                    const badgeBg = isZero ? 'rgba(239, 68, 68, 0.15)' : 'rgba(245, 158, 11, 0.15)';
                    const badgeBorder = isZero ? 'rgba(239, 68, 68, 0.4)' : 'rgba(245, 158, 11, 0.4)';
                    const badgeColor = isZero ? '#f87171' : '#fbbf24';
                    const badgeText = isZero ? '🔴 0 unit (Habis)' : `🟡 Sisa ${a.stock} unit`;
                    const durStr = a.duration ? ` • ${a.duration}` : '';
                    const titleText = a.name ? `${a.emoji || '📦'} ${a.name}${durStr}` : a.product;

                    html += `
                        <div class="low-stock-card" style="background: var(--aurora-surface-subtle); border: 1px solid ${isZero ? 'rgba(239, 68, 68, 0.3)' : 'rgba(245, 158, 11, 0.25)'}; border-left: 3.5px solid ${isZero ? '#ef4444' : '#f59e0b'}; border-radius: 8px; padding: 10px 12px; display: flex; justify-content: space-between; align-items: center; gap: 10px; transition: transform 0.15s, border-color 0.15s;">
                            <div style="min-width: 0; flex: 1;">
                                <div style="font-size: 13px; font-weight: 700; color: var(--aurora-text); white-space: nowrap; overflow: hidden; text-overflow: ellipsis;" title="${escapeHtml(titleText)}">
                                    ${escapeHtml(titleText)}
                                </div>
                                <div style="display: flex; gap: 6px; align-items: center; margin-top: 4px; font-size: 11px;">
                                    <span style="background: ${badgeBg}; border: 1px solid ${badgeBorder}; color: ${badgeColor}; padding: 1px 6px; border-radius: 4px; font-weight: 700;">
                                        ${badgeText}
                                    </span>
                                    <span style="color: var(--text-muted); font-size: 10.5px;">${escapeHtml(a.supplier_id || '')}</span>
                                </div>
                            </div>
                            ${a.id ? `
                            <button type="button" class="btn btn-secondary btn-xs" onclick="openProductEditModal(${a.id})" style="font-size: 11px; padding: 4px 8px; white-space: nowrap;">
                                ✏️ Edit
                            </button>
                            ` : ''}
                        </div>
                    `;
                });

                html += `
                        </div>
                    </div>
                `;
            }
            container.innerHTML = html;
        }
    }
    
    if (advice?.length) {
        const container = document.getElementById('balance-advice');
        if (container) {
            container.innerHTML = advice.map(a => {
                const pct = a.optimal_balance > 0 ? 
                    Math.min((a.current_balance / a.optimal_balance) * 100, 100) : 0;
                const fillClass = a.urgency;
                
                return `
                    <div class="balance-card">
                        <div class="balance-header">
                            <span class="supplier-status ${a.urgency === 'ok' ? 'active' : 
                                  a.urgency === 'warning' ? 'low_balance' : 'error'}"></span>
                            <strong>${a.supplier_name}</strong>
                            <span class="text-muted" style="margin-left: auto;">${a.product_count} produk</span>
                        </div>
                        <div class="balance-bar">
                            <div class="balance-fill ${fillClass}" style="width: ${pct}%"></div>
                        </div>
                        <div style="display: flex; justify-content: space-between; font-size: 12px;">
                            <span>Saldo: <strong class="${a.urgency === 'ok' ? 'text-green' : 'text-red'}">
                                $${a.current_balance.toFixed(2)}</strong></span>
                            <span class="text-muted">Min: $${a.minimum_balance.toFixed(2)}</span>
                            <span class="text-muted">Target Rekomendasi: $${a.recommended_balance.toFixed(2)}</span>
                        </div>
                        ${a.needs_topup ? `<div style="margin-top: 8px; font-size: 12px;" class="text-orange">
                            ⬆️ Saran Top-up AI: <strong>+$${a.topup_amount.toFixed(2)}</strong>
                        </div>` : ''}
                    </div>
                `;
            }).join('');
        }
    }
}

// ── Modals & Toast Utilities ────────────────────────────────

function openModal(id) {
    const el = document.getElementById(id);
    if (el) el.classList.add('active');
}

function closeModal(id) {
    const el = document.getElementById(id);
    if (el) el.classList.remove('active');
}

document.querySelectorAll('.modal-backdrop').forEach(backdrop => {
    backdrop.addEventListener('click', (e) => {
        if (e.target === backdrop) {
            backdrop.classList.remove('active');
        }
    });
});

function showToast(message, type = 'success') {
    const container = document.getElementById('toast-container');
    if (!container) return;

    const toast = document.createElement('div');
    toast.className = `toast ${type}`;
    toast.textContent = message;

    container.appendChild(toast);

    setTimeout(() => {
        toast.style.animation = 'slideOut 0.3s ease forwards';
        setTimeout(() => toast.remove(), 300);
    }, 3500);
}

function copyDomain() {
    const text = document.getElementById('public-domain-url')?.textContent || 'http://heyalk-bot.101.32.245.240.nip.io';
    navigator.clipboard.writeText(text).then(() => {
        showToast('📋 Link domain disalin ke clipboard!');
    }).catch(() => {
        showToast('Link domain: ' + text);
    });
}

function updateTimestamp() {
    const el = document.getElementById('last-update');
    if (el) el.textContent = `Updated ${new Date().toLocaleTimeString('id-ID')} WIB`;
}

function forceRefresh() {
    const activeSection = document.querySelector('.nav-links li.active a');
    if (activeSection) {
        loadSectionData(activeSection.dataset.section);
    }
    showToast('🔄 Data berhasil dimuat ulang');
}

// ── Currency & 50% Margin Automation ─────────────────────────

// (currentUsdRate already declared at top)

async function fetchCurrencyRate() {
    const data = await fetchAPI('currency/rate');
    if (data && data.rate) {
        currentUsdRate = data.rate;
        const rateEl = document.getElementById('header-usd-rate');
        if (rateEl) rateEl.textContent = `1 USD = ${data.rate_formatted || ('Rp ' + Number(data.rate).toLocaleString('id-ID'))}`;
        const inputEl = document.getElementById('set-usd-rate');
        if (inputEl && !inputEl.value) inputEl.value = Math.round(data.rate);
    }
}

async function refreshCurrencyRate() {
    const rateEl = document.getElementById('header-usd-rate');
    const refreshBtn = document.querySelector('.btn-rate-refresh');
    if (refreshBtn) refreshBtn.classList.add('spinning');
    showToast('🌐 Memeriksa kurs USD/IDR real-time dari API pasar keuangan...');

    const res = await fetchAPI('currency/refresh', { method: 'POST' });
    if (refreshBtn) refreshBtn.classList.remove('spinning');

    if (res && res.success) {
        currentUsdRate = res.rate;
        if (rateEl) rateEl.textContent = `1 USD = ${res.rate_formatted}`;
        const inputEl = document.getElementById('set-usd-rate');
        if (inputEl) inputEl.value = Math.round(res.rate);
        showToast(`🟢 ${res.message}`);
        await loadProducts();
    } else {
        showToast('⚠️ Gagal memperbarui kurs real-time, menggunakan kurs lokal.', 'error');
    }
}

async function apply50PercentMargin() {
    showToast('⚡ Menghitung ulang seluruh harga produk: Modal USD × Kurs Real-time + Margin 50% (Bulat Ribuan IDR)...');
    const res = await fetchAPI('currency/apply_margin', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ margin: 50.0 }),
    });

    if (res && res.success) {
        showToast(`🎉 Sukses! ${res.updated_count} produk diperbarui dengan margin 50% bulat ribuan pada kurs 1 USD = Rp ${res.usd_rate.toLocaleString('id-ID')}`);
        await loadProducts();
    } else {
        showToast('❌ Gagal menerapkan margin otomatis', 'error');
    }
}

// ═══════════════════════════════════════════════════════
// CHART.JS ANALYTICS SYSTEM
// ═══════════════════════════════════════════════════════

let revenueChartInstance = null;
let orderDonutChartInstance = null;
let categoryBarChartInstance = null;

// Chart.js global defaults for Midnight Aurora / Frosted Periwinkle theme
if (typeof Chart !== 'undefined') {
    const pal = getAuroraChartPalette();
    Chart.defaults.color = pal.text;
    Chart.defaults.borderColor = pal.grid;
    Chart.defaults.font.family = "'Inter', sans-serif";
    Chart.defaults.font.size = 11;
    Chart.defaults.plugins.legend.labels.usePointStyle = true;
    Chart.defaults.plugins.legend.labels.pointStyleWidth = 8;
    Chart.defaults.plugins.legend.labels.padding = 16;
}

function createGradientFill(ctx, color1, color2, height = 220) {
    const gradient = ctx.createLinearGradient(0, 0, 0, height);
    gradient.addColorStop(0, color1);
    gradient.addColorStop(1, color2);
    return gradient;
}

function initRevenueChart(labels, revenueData, profitData) {
    const canvas = document.getElementById('revenueChart');
    if (!canvas || typeof Chart === 'undefined') return;
    
    if (revenueChartInstance) revenueChartInstance.destroy();
    
    const t = getAuroraChartPalette();
    const ctx = canvas.getContext('2d');
    const revGrad = createGradientFill(ctx, 'rgba(59, 130, 246, 0.24)', 'rgba(59, 130, 246, 0.0)');
    const profGrad = createGradientFill(ctx, 'rgba(16, 185, 129, 0.20)', 'rgba(16, 185, 129, 0.0)');
    
    revenueChartInstance = new Chart(ctx, {
        type: 'line',
        data: {
            labels: labels,
            datasets: [
                {
                    label: 'Revenue (IDR)',
                    data: revenueData,
                    borderColor: t.accent,
                    backgroundColor: revGrad,
                    borderWidth: 2.2,
                    fill: true,
                    tension: 0.4,
                    pointRadius: 0,
                    pointHitRadius: 20,
                    pointBackgroundColor: t.accent,
                    pointBorderColor: t.donutBorder,
                    pointBorderWidth: 2,
                    pointHoverRadius: 5,
                },
                {
                    label: 'Profit (IDR)',
                    data: profitData,
                    borderColor: t.green,
                    backgroundColor: profGrad,
                    borderWidth: 2,
                    fill: true,
                    tension: 0.4,
                    pointRadius: 0,
                    pointHitRadius: 20,
                    pointBackgroundColor: t.green,
                    pointBorderColor: t.donutBorder,
                    pointBorderWidth: 2,
                    pointHoverRadius: 5,
                },
            ],
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            interaction: { mode: 'index', intersect: false },
            plugins: {
                legend: { position: 'top', align: 'end', labels: { color: t.text, usePointStyle: true, pointStyle: 'circle', boxWidth: 7, font: { family: "'Inter', sans-serif", size: 11 } } },
                tooltip: {
                    backgroundColor: t.tooltipBg,
                    borderColor: t.tooltipBorder,
                    titleColor: t.tooltipTitle,
                    bodyColor: t.tooltipBody,
                    borderWidth: 1,
                    cornerRadius: 10,
                    padding: 12,
                    usePointStyle: true,
                    titleFont: { family: "'Plus Jakarta Sans', sans-serif", weight: '700' },
                    callbacks: {
                        label: ctx => ` ${ctx.dataset.label}: Rp ${ctx.parsed.y.toLocaleString('id-ID')}`,
                    },
                },
            },
            scales: {
                x: {
                    border: { display: false },
                    grid: { display: false },
                    ticks: { color: t.text, maxRotation: 0, autoSkip: true, maxTicksLimit: 7, padding: 8, font: { family: "'Inter', sans-serif", size: 10.5 } },
                },
                y: {
                    beginAtZero: true,
                    suggestedMax: 100000,
                    border: { display: false },
                    grid: { color: t.grid, tickLength: 0 },
                    ticks: {
                        color: t.text,
                        maxTicksLimit: 5,
                        padding: 10,
                        callback: v => v === 0 ? 'Rp 0' : v >= 1000000 ? 'Rp ' + (v / 1000000).toFixed(1).replace(/\.0$/, '') + 'jt' : v >= 1000 ? 'Rp ' + (v / 1000).toFixed(0) + 'rb' : 'Rp ' + v,
                        font: { family: "'JetBrains Mono', monospace", size: 10.5 },
                    },
                },
            },
        },
    });
}

function initOrderDonutChart(delivered, pending, failed, processing) {
    const canvas = document.getElementById('orderDonutChart');
    if (!canvas || typeof Chart === 'undefined') return;
    
    if (orderDonutChartInstance) orderDonutChartInstance.destroy();
    
    const t = getAuroraChartPalette();
    const ctx = canvas.getContext('2d');
    const total = delivered + pending + failed + processing;
    
    orderDonutChartInstance = new Chart(ctx, {
        type: 'doughnut',
        data: {
            labels: ['Delivered', 'Pending', 'Processing', 'Failed'],
            datasets: [{
                data: [delivered, pending, processing, failed],
                backgroundColor: ['#38bdf8', '#f59e0b', '#3b82f6', '#f43f5e'],
                borderColor: t.donutBorder,
                borderWidth: 2,
                borderRadius: 5,
                spacing: 2,
                hoverBorderWidth: 0,
                hoverOffset: 6,
            }],
        },
        options: {
            responsive: true,
            maintainAspectRatio: true,
            cutout: '74%',
            plugins: {
                legend: {
                    position: 'bottom',
                    labels: { color: t.text, padding: 12, font: { family: "'Inter', sans-serif", size: 11 }, usePointStyle: true, pointStyle: 'circle', boxWidth: 7 },
                },
                tooltip: {
                    backgroundColor: t.tooltipBg,
                    borderColor: t.tooltipBorder,
                    titleColor: t.tooltipTitle,
                    bodyColor: t.tooltipBody,
                    borderWidth: 1,
                    cornerRadius: 10,
                    padding: 10,
                    callbacks: {
                        label: ctx => {
                            const pct = total > 0 ? ((ctx.parsed / total) * 100).toFixed(1) : 0;
                            return ` ${ctx.label}: ${ctx.parsed} (${pct}%)`;
                        },
                    },
                },
            },
        },
        plugins: [{
            id: 'centerText',
            afterDraw(chart) {
                const pal = getAuroraChartPalette();
                const { width, height, ctx } = chart;
                ctx.save();
                ctx.textAlign = 'center';
                ctx.textBaseline = 'middle';
                const cx = width / 2;
                const cy = height / 2 - 10;
                ctx.font = "800 22px 'Plus Jakarta Sans', 'Inter', sans-serif";
                ctx.fillStyle = pal.title;
                ctx.fillText(total, cx, cy);
                ctx.font = "600 10px 'Inter', sans-serif";
                ctx.fillStyle = pal.text;
                ctx.fillText('TOTAL', cx, cy + 18);
                ctx.restore();
            },
        }],
    });
}

function initCategoryBarChart(categories, counts) {
    const canvas = document.getElementById('categoryBarChart');
    if (!canvas || typeof Chart === 'undefined') return;
    
    if (categoryBarChartInstance) categoryBarChartInstance.destroy();
    
    const t = getAuroraChartPalette();
    const ctx = canvas.getContext('2d');
    const colors = ['#3b82f6', '#818cf8', '#38bdf8', '#10b981', '#f59e0b', '#eab308', '#ec4899', '#60a5fa'];
    
    categoryBarChartInstance = new Chart(ctx, {
        type: 'bar',
        data: {
            labels: categories,
            datasets: [{
                label: 'Produk',
                data: counts,
                backgroundColor: categories.map((_, i) => colors[i % colors.length] + '55'),
                borderColor: categories.map((_, i) => colors[i % colors.length]),
                borderWidth: 1.5,
                borderRadius: 6,
                borderSkipped: false,
                maxBarThickness: 32,
                hoverBackgroundColor: categories.map((_, i) => colors[i % colors.length] + '99'),
            }],
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                legend: { display: false },
                tooltip: {
                    backgroundColor: t.tooltipBg,
                    borderColor: t.tooltipBorder,
                    titleColor: t.tooltipTitle,
                    bodyColor: t.tooltipBody,
                    borderWidth: 1,
                    cornerRadius: 10,
                    padding: 10,
                },
            },
            scales: {
                x: {
                    border: { display: false },
                    grid: { display: false },
                    ticks: { color: t.text, maxRotation: 0, font: { family: "'Inter', sans-serif", size: 10.5 } },
                },
                y: {
                    beginAtZero: true,
                    border: { display: false },
                    grid: { color: t.grid, tickLength: 0 },
                    ticks: { color: t.text, stepSize: 1, font: { family: "'JetBrains Mono', monospace", size: 10.5 } },
                },
            },
        },
    });
}

async function loadAnalytics() {
    const days = parseInt(document.getElementById('chart-range-select')?.value || 30);
    const [stats, products, summary] = await Promise.all([
        fetchAPI(`stats?days=${days}`),
        fetchAPI('products'),
        fetchAPI('system/summary'),
    ]);
    
    // Analytics mini stat cards
    if (stats?.summary) {
        const s = stats.summary;
        const rate = currentUsdRate || 16300;
        
        const revEl = document.getElementById('a-total-revenue');
        const profEl = document.getElementById('a-total-profit');
        const ordEl = document.getElementById('a-total-orders');
        const sucEl = document.getElementById('a-success-rate');
        
        const revIDR = (s.total_revenue || 0) * rate;
        const profIDR = (s.total_profit || 0) * rate;
        
        if (revEl) revEl.textContent = `Rp ${Math.round(revIDR).toLocaleString('id-ID')}`;
        if (profEl) profEl.textContent = `Rp ${Math.round(profIDR).toLocaleString('id-ID')}`;
        if (ordEl) ordEl.textContent = s.total_orders || 0;
        
        const delivered = s.delivered_count || 0;
        const totalOrd = s.total_orders || 0;
        const successRate = totalOrd > 0 ? ((delivered / totalOrd) * 100).toFixed(0) : 0;
        if (sucEl) sucEl.textContent = `${successRate}%`;
        
        // Revenue chart with 100% REAL database records
        const dailyMap = {};
        if (stats?.daily && Array.isArray(stats.daily)) {
            stats.daily.forEach(row => {
                dailyMap[row.date] = {
                    revenue: Number(row.revenue || 0) * rate,
                    profit: Number(row.profit || 0) * rate,
                };
            });
        }

        const labels = [];
        const revData = [];
        const profData = [];
        const today = new Date();
        
        for (let i = days - 1; i >= 0; i--) {
            const d = new Date(today);
            d.setDate(d.getDate() - i);
            const yyyy = d.getFullYear();
            const mm = String(d.getMonth() + 1).padStart(2, '0');
            const dd = String(d.getDate()).padStart(2, '0');
            const dateKey = `${yyyy}-${mm}-${dd}`;

            labels.push(d.toLocaleDateString('id-ID', { day: '2-digit', month: 'short' }));
            const dayRow = dailyMap[dateKey];
            if (dayRow) {
                revData.push(Math.round(dayRow.revenue));
                profData.push(Math.round(dayRow.profit));
            } else {
                revData.push(0);
                profData.push(0);
            }
        }
        
        initRevenueChart(labels, revData, profData);
        
        // Order donut with REAL database counts
        const pending = s.pending_count || 0;
        const failed = s.failed_count || 0;
        const processing = s.processing_count || 0;
        initOrderDonutChart(delivered, pending, failed, processing);
    }
    
    // Category distribution from products
    if (products?.length) {
        const catMap = {};
        products.forEach(p => {
            const cat = p.category || 'Lainnya';
            catMap[cat] = (catMap[cat] || 0) + 1;
        });
        const sortedCats = Object.entries(catMap).sort((a, b) => b[1] - a[1]);
        initCategoryBarChart(
            sortedCats.map(c => c[0]),
            sortedCats.map(c => c[1])
        );
    }
    
    // Supplier balance allocation
    if (summary) {
        const dcBal = summary.digitalcore?.balance || 0;
        const primeBal = summary.prime_digital?.balance || 0;
        const blazeBal = summary.blaze_ott?.balance || 0;
        const nexvoraBal = summary.nexvora?.balance || 0;
        const nanolaromaBal = summary.nanolaroma?.balance || 0;
        const total = dcBal + primeBal + blazeBal + nexvoraBal + nanolaromaBal;
        const rate = currentUsdRate || 16300;
        
        const dcPct = total > 0 ? (dcBal / total) * 100 : 20;
        const primePct = total > 0 ? (primeBal / total) * 100 : 20;
        const blazePct = total > 0 ? (blazeBal / total) * 100 : 20;
        const nexvoraPct = total > 0 ? (nexvoraBal / total) * 100 : 20;
        const nanolaromaPct = total > 0 ? (nanolaromaBal / total) * 100 : 20;
        
        const dcBar = document.getElementById('alloc-dc');
        const primeBar = document.getElementById('alloc-prime');
        const blazeBar = document.getElementById('alloc-blaze');
        const nexvoraBar = document.getElementById('alloc-nexvora');
        const nanolaromaBar = document.getElementById('alloc-nanolaroma');
        const dcVal = document.getElementById('alloc-dc-val-analytics') || document.getElementById('alloc-dc-val');
        const primeVal = document.getElementById('alloc-prime-val-analytics') || document.getElementById('alloc-prime-val');
        const blazeVal = document.getElementById('alloc-blaze-val-analytics');
        const nexvoraVal = document.getElementById('alloc-nexvora-val-analytics');
        const nanolaromaVal = document.getElementById('alloc-nanolaroma-val-analytics');
        const totalEl = document.getElementById('alloc-total');
        const totalIdr = document.getElementById('alloc-total-idr');
        
        if (dcBar) dcBar.style.width = `${dcPct}%`;
        if (primeBar) primeBar.style.width = `${primePct}%`;
        if (blazeBar) blazeBar.style.width = `${blazePct}%`;
        if (nexvoraBar) nexvoraBar.style.width = `${nexvoraPct}%`;
        if (nanolaromaBar) nanolaromaBar.style.width = `${nanolaromaPct}%`;
        if (dcVal) dcVal.textContent = `$${dcBal.toFixed(2)}`;
        if (primeVal) primeVal.textContent = `$${primeBal.toFixed(2)}`;
        if (blazeVal) blazeVal.textContent = `$${blazeBal.toFixed(2)}`;
        if (nexvoraVal) nexvoraVal.textContent = `$${nexvoraBal.toFixed(2)}`;
        if (nanolaromaVal) nanolaromaVal.textContent = `$${nanolaromaBal.toFixed(2)}`;
        if (totalEl) totalEl.textContent = `$${total.toFixed(2)}`;
        if (totalIdr) totalIdr.textContent = `Rp ${Math.round(total * rate).toLocaleString('id-ID')}`;
    }
    
    // AI Insights
    const report = await fetchAPI('report');
    const container = document.getElementById('analytics-content');
    if (container && report?.recommendations?.length) {
        container.innerHTML = report.recommendations.map(rec => {
            let cls = '';
            if (rec.includes('🔴') || rec.includes('KRITIS')) cls = 'critical';
            else if (rec.includes('⚠️') || rec.includes('WARNING')) cls = 'warning';
            return `<div class="recommendation-item ${cls}">${rec}</div>`;
        }).join('');
    } else if (container) {
        container.innerHTML = `
            <div style="background: rgba(16, 185, 129, 0.06); border: 1px solid rgba(16, 185, 129, 0.2); border-radius: 10px; padding: 16px; text-align: center; color: #34d399; font-size: 13px;">
                ✅ <b>Semua Sistem Optimal:</b> Tidak ada anomali terdeteksi.
            </div>
        `;
    }
}

function updateRevenueChart() {
    loadAnalytics();
}

// ── Initial Load ────────────────────────────────────────────

fetchCurrencyRate();
loadPromoCampaignSettings();

const validSections = ['overview', 'products', 'suppliers', 'smart-router', 'settings', 'bot-panels', 'promo-campaign', 'promo-canva', 'broadcast', 'orders', 'interactions', 'analytics', 'orchestrator'];

function bootInitialSection() {
    const initialHash = (window.location.hash || '').replace('#', '').trim();
    const savedSection = localStorage.getItem('heyalk_active_section');
    const startSection = (initialHash && validSections.includes(initialHash))
        ? initialHash
        : (savedSection && validSections.includes(savedSection) ? savedSection : 'overview');

    setActiveSection(startSection);
}

// Defer initial section activation until after all top-level `let` declarations in dashboard.js are initialized
if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', bootInitialSection);
} else {
    setTimeout(bootInitialSection, 0);
}

window.addEventListener('hashchange', () => {
    const hash = (window.location.hash || '').replace('#', '').trim();
    if (hash && validSections.includes(hash)) {
        setActiveSection(hash);
    }
});

// Auto-refresh every 60 seconds
setInterval(() => {
    const activeSection = document.querySelector('.nav-links li.active a') || document.querySelector('.bottom-nav a.active');
    if (activeSection && activeSection.dataset.section) {
        loadSectionData(activeSection.dataset.section);
    }
}, 25000);

// Pre-fetch search cache in the background so search is ready immediately
async function preloadSearchCache() {
    try {
        const [prods, ords, sups] = await Promise.all([
            fetchAPI('products'),
            fetchAPI('orders?limit=100'),
            fetchAPI('suppliers')
        ]);
        if (prods && Array.isArray(prods)) currentProducts = prods;
        if (ords && Array.isArray(ords)) cachedOrders = ords;
        if (sups && Array.isArray(sups)) cachedSuppliers = sups;
    } catch (e) {
        console.warn('Preload search cache failed:', e);
    }
}
setTimeout(preloadSearchCache, 400);

// ═══════════════════════════════════════════════════════════════
// 🤖 BOT STORE PANELS & SUB-MENU MANAGEMENT
// ═══════════════════════════════════════════════════════════════

let cachedBotPanels = {};
let activeBotPanelKey = 'store';

async function loadBotPanelsSettings() {
    try {
        const res = await fetchAPI('settings/bot-panels');
        if (res && res.success && res.panels) {
            cachedBotPanels = res.panels;
            renderBotPanelTabs();
            selectBotPanelTab(activeBotPanelKey || 'store');
        } else {
            console.error('Failed to load bot panels:', res);
        }
    } catch (e) {
        console.error('Error loading bot panels:', e);
    }
}

function renderBotPanelTabs() {
    const tabsContainer = document.getElementById('bot-panel-tabs');
    if (!tabsContainer) return;

    const panelKeys = Object.keys(cachedBotPanels);
    if (!panelKeys.length) return;

    tabsContainer.innerHTML = panelKeys.map(key => {
        const p = cachedBotPanels[key];
        const isActive = key === activeBotPanelKey;
        const iconClean = p.clean_icon || p.default_icon || '📦';
        return `
            <button type="button" class="bot-panel-tab-btn ${isActive ? 'active' : ''}" onclick="selectBotPanelTab('${key}')" id="tab-bot-panel-${key}">
                <span>${iconClean}</span>
                <span>${p.badge || p.name}</span>
            </button>
        `;
    }).join('');
}

function selectBotPanelTab(key) {
    if (!cachedBotPanels[key]) {
        const keys = Object.keys(cachedBotPanels);
        if (keys.length) key = keys[0];
        else return;
    }

    activeBotPanelKey = key;

    // Update active tab buttons
    document.querySelectorAll('.bot-panel-tab-btn').forEach(btn => {
        btn.classList.remove('active');
    });
    const tabBtn = document.getElementById(`tab-bot-panel-${key}`);
    if (tabBtn) tabBtn.classList.add('active');

    const panel = cachedBotPanels[key];

    // Update Header badges
    const nameEl = document.getElementById('bot-panel-badge-name');
    const keyEl = document.getElementById('bot-panel-badge-key');
    if (nameEl) nameEl.textContent = `${panel.clean_icon || panel.default_icon} ${panel.name}`;
    if (keyEl) keyEl.textContent = `menu:${key}`;

    // Populate input fields
    const iconInput = document.getElementById('bot-panel-icon-input');
    const btnInput = document.getElementById('bot-panel-btn-input');
    const descInput = document.getElementById('bot-panel-desc-input');

    if (iconInput) iconInput.value = panel.icon || panel.default_icon || '';
    if (btnInput) btnInput.value = panel.btn_text || panel.default_btn || '';
    if (descInput) descInput.value = panel.description || panel.default_desc || '';

    // Populate Dynamic Variables Chips
    const varsChipsContainer = document.getElementById('bot-panel-vars-chips');
    const varsContainer = document.getElementById('bot-panel-vars-container');
    if (varsChipsContainer && varsContainer) {
        const vars = panel.variables || [];
        if (vars.length > 0) {
            varsContainer.style.display = 'flex';
            varsChipsContainer.innerHTML = vars.map(v => `
                <button type="button" class="chip-var" onclick="insertBotPanelTag('${v}')" title="Klik untuk sisipkan ${v} ke deskripsi">
                    + ${v}
                </button>
            `).join('');
        } else {
            varsChipsContainer.innerHTML = '<span style="font-size: 11px; color: var(--text-muted); font-style: italic;">Tidak memerlukan variabel dinamis</span>';
        }
    }

    updateBotPanelLivePreview();
}

function setPanelIcon(emoji) {
    const iconInput = document.getElementById('bot-panel-icon-input');
    if (iconInput) {
        iconInput.value = emoji;
        updateBotPanelLivePreview();
    }
}

function insertPanelFormat(type) {
    const textarea = document.getElementById('bot-panel-desc-input');
    if (!textarea) return;

    const start = textarea.selectionStart;
    const end = textarea.selectionEnd;
    const val = textarea.value;
    const selectedText = val.substring(start, end);

    let replacement = '';
    switch (type) {
        case 'bold':
            replacement = selectedText ? `<b>${selectedText}</b>` : '<b>Teks Tebal</b>';
            break;
        case 'italic':
            replacement = selectedText ? `<i>${selectedText}</i>` : '<i>Teks Miring</i>';
            break;
        case 'blockquote':
            replacement = selectedText ? `<blockquote>${selectedText}</blockquote>` : '<blockquote>💡 Tuliskan kutipan atau informasi penting di sini...</blockquote>';
            break;
        case 'code':
            replacement = selectedText ? `<code>${selectedText}</code>` : '<code>KODE_LISENSI_123</code>';
            break;
        case 'divider':
            replacement = '\n━━━━━━━━━━━━━━━━━━━━\n';
            break;
        case 'points':
            replacement = '\n• 💎 <b>Poin 1:</b> Keterangan\n• ⚡ <b>Poin 2:</b> Keterangan\n• 🛡️ <b>Poin 3:</b> Keterangan\n';
            break;
        default:
            return;
    }

    textarea.value = val.substring(0, start) + replacement + val.substring(end);
    textarea.focus();
    textarea.selectionStart = start + replacement.length;
    textarea.selectionEnd = start + replacement.length;
    updateBotPanelLivePreview();
}

function insertBotPanelTag(tag) {
    const textarea = document.getElementById('bot-panel-desc-input');
    if (!textarea) return;

    const start = textarea.selectionStart;
    const end = textarea.selectionEnd;
    const val = textarea.value;

    textarea.value = val.substring(0, start) + tag + val.substring(end);
    textarea.focus();
    textarea.selectionStart = start + tag.length;
    textarea.selectionEnd = start + tag.length;
    updateBotPanelLivePreview();
}

function updateBotPanelLivePreview() {
    const iconInput = document.getElementById('bot-panel-icon-input');
    const btnInput = document.getElementById('bot-panel-btn-input');
    const descInput = document.getElementById('bot-panel-desc-input');
    const liveBody = document.getElementById('bot-panel-live-body');
    const liveKeyboard = document.getElementById('bot-panel-live-keyboard');

    if (!descInput || !liveBody) return;

    let rawDesc = descInput.value || '';
    const rawIcon = (iconInput ? iconInput.value : '').trim() || '📦';
    const rawBtn = (btnInput ? btnInput.value : '').trim() || 'Menu';

    // Mock dynamic variables for authentic preview
    const mockVars = {
        '{name}': 'Budi Santoso',
        '{username}': 'budisantoso',
        '{user_id}': '689214710',
        '{balance}': 'Rp 250.000',
        '{total_orders}': '14',
        '{admin_username}': 'heyalk_store_cs',
        '{count}': '3',
    };

    let previewHtml = rawDesc;
    for (const [k, v] of Object.entries(mockVars)) {
        previewHtml = previewHtml.split(k).join(v);
    }

    // Clean tg-emoji tag into simple inner emoji for preview bubble
    previewHtml = previewHtml.replace(/<tg-emoji[^>]*>(.*?)<\/tg-emoji>/gi, '$1');

    // Clean button icon (strip html tags)
    const cleanIcon = rawIcon.replace(/<[^>]+>/g, '').trim() || '📦';

    // Render body in bubble
    liveBody.innerHTML = previewHtml;

    // Render Keyboard preview
    if (liveKeyboard) {
        let keyboardHtml = '';
        if (activeBotPanelKey === 'main') {
            keyboardHtml = `
                <div class="tg-button" style="margin-top: 0; background: linear-gradient(135deg, rgba(59, 130, 246, 0.4), rgba(139, 92, 246, 0.4));">${cleanIcon} ${rawBtn}</div>
                <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 6px;">
                    <div class="tg-button" style="margin-top: 0;">🧾 Pesanan Saya</div>
                    <div class="tg-button" style="margin-top: 0;">💳 Saldo: Rp 250.000</div>
                </div>
                <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 6px;">
                    <div class="tg-button" style="margin-top: 0;">🔔 Notifikasi</div>
                    <div class="tg-button" style="margin-top: 0;">💬 Bantuan CS</div>
                </div>
            `;
        } else if (activeBotPanelKey === 'store') {
            keyboardHtml = `
                <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 6px;">
                    <div class="tg-button" style="margin-top: 0;">🤖 AI & Tools</div>
                    <div class="tg-button" style="margin-top: 0;">🎬 Streaming</div>
                </div>
                <div class="tg-button" style="margin-top: 0; background: linear-gradient(135deg, rgba(59, 130, 246, 0.35), rgba(139, 92, 246, 0.35));">${cleanIcon} ${rawBtn} (Aktif)</div>
                <div class="tg-button" style="margin-top: 0; background: rgba(255,255,255,0.06); font-size: 11px;">« Kembali ke Menu Utama</div>
            `;
        } else if (activeBotPanelKey === 'balance') {
            keyboardHtml = `
                <div class="tg-button" style="margin-top: 0; background: linear-gradient(135deg, rgba(16, 185, 129, 0.4), rgba(59, 130, 246, 0.4));">➕ Isi Saldo Otomatis (QRIS / Bank)</div>
                <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 6px;">
                    <div class="tg-button" style="margin-top: 0;">📜 Riwayat Deposit</div>
                    <div class="tg-button" style="margin-top: 0;">« Menu Utama</div>
                </div>
            `;
        } else {
            keyboardHtml = `
                <div class="tg-button" style="margin-top: 0; background: linear-gradient(135deg, rgba(59, 130, 246, 0.35), rgba(139, 92, 246, 0.35));">${cleanIcon} ${rawBtn}</div>
                <div class="tg-button" style="margin-top: 0; background: rgba(255,255,255,0.06); font-size: 11px;">« Kembali ke Menu Utama</div>
            `;
        }
        liveKeyboard.innerHTML = keyboardHtml;
    }
}

async function saveCurrentBotPanel() {
    if (!activeBotPanelKey) return;

    const iconInput = document.getElementById('bot-panel-icon-input');
    const btnInput = document.getElementById('bot-panel-btn-input');
    const descInput = document.getElementById('bot-panel-desc-input');

    const icon = iconInput ? iconInput.value.trim() : '';
    const btn_text = btnInput ? btnInput.value.trim() : '';
    const description = descInput ? descInput.value.trim() : '';

    try {
        const payload = {
            key: activeBotPanelKey,
            icon: icon,
            btn_text: btn_text,
            description: description
        };

        const res = await fetch('/api/settings/bot-panels', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        });
        const data = await res.json();

        if (data && data.success) {
            showToast(`✅ Panel '${cachedBotPanels[activeBotPanelKey]?.name || activeBotPanelKey}' berhasil disimpan & aktif di bot!`, 'success');
            if (data.panels) {
                cachedBotPanels = data.panels;
                renderBotPanelTabs();
                selectBotPanelTab(activeBotPanelKey);
            }
        } else {
            showToast(`❌ Gagal menyimpan panel: ${data.error || 'Unknown error'}`, 'error');
        }
    } catch (e) {
        console.error('Save panel error:', e);
        showToast('❌ Gagal menghubungi server saat menyimpan panel!', 'error');
    }
}

async function resetCurrentBotPanel() {
    if (!activeBotPanelKey) return;
    const pName = cachedBotPanels[activeBotPanelKey]?.name || activeBotPanelKey;

    if (!confirm(`Kembalikan panel '${pName}' ke teks dan ikon bawaan pabrik?`)) {
        return;
    }

    try {
        const res = await fetch('/api/settings/bot-panels/reset', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ key: activeBotPanelKey })
        });
        const data = await res.json();

        if (data && data.success) {
            showToast(`🔄 Panel '${pName}' berhasil direset ke bawaan pabrik!`, 'success');
            if (data.panels) {
                cachedBotPanels = data.panels;
                renderBotPanelTabs();
                selectBotPanelTab(activeBotPanelKey);
            }
        } else {
            showToast(`❌ Gagal reset panel: ${data.error || 'Unknown error'}`, 'error');
        }
    } catch (e) {
        console.error('Reset panel error:', e);
        showToast('❌ Gagal menghubungi server saat reset panel!', 'error');
    }
}

async function saveAllBotPanels() {
    // Collect current editor changes into cachedBotPanels first
    if (activeBotPanelKey && cachedBotPanels[activeBotPanelKey]) {
        const iconInput = document.getElementById('bot-panel-icon-input');
        const btnInput = document.getElementById('bot-panel-btn-input');
        const descInput = document.getElementById('bot-panel-desc-input');
        if (iconInput) cachedBotPanels[activeBotPanelKey].icon = iconInput.value.trim();
        if (btnInput) cachedBotPanels[activeBotPanelKey].btn_text = btnInput.value.trim();
        if (descInput) cachedBotPanels[activeBotPanelKey].description = descInput.value.trim();
    }

    try {
        const res = await fetch('/api/settings/bot-panels', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ panels: cachedBotPanels })
        });
        const data = await res.json();

        if (data && data.success) {
            showToast('🚀 Semua konfigurasi panel & sub-menu bot berhasil disimpan!', 'success');
            if (data.panels) {
                cachedBotPanels = data.panels;
                renderBotPanelTabs();
                selectBotPanelTab(activeBotPanelKey);
            }
        } else {
            showToast(`❌ Gagal simpan semua panel: ${data.error || 'Unknown error'}`, 'error');
        }
    } catch (e) {
        console.error('Save all panels error:', e);
        showToast('❌ Gagal menghubungi server saat menyimpan semua panel!', 'error');
    }
}

// ══════════════════════════════════════════════════════════════
// BUYER INTERACTION DETECTION & REALTIME RADAR MODULE
// ══════════════════════════════════════════════════════════════

let currentInteractionRange = 'today';
let interactionSseSource = null;
let interactionData = null;
let interactionTimelineChart = null;
let interactionFeatureDonutChart = null;
let liveFeedEvents = [];
let liveFeedFilterQuery = '';
let interactionPollingFallbackTimer = null;

async function loadInteractions() {
    // 1. Ensure live stream connection is established
    initInteractionsSSE();

    // 2. Fetch full analytical summary for the current range
    await refreshInteractionsData();
}

async function refreshInteractionsData() {
    let url = `/api/interactions/summary?range=${encodeURIComponent(currentInteractionRange)}`;
    const startVal = document.getElementById('ia-date-start')?.value;
    const endVal = document.getElementById('ia-date-end')?.value;
    if (currentInteractionRange === 'custom' && startVal) {
        url = `/api/interactions/summary?start=${encodeURIComponent(startVal)}&end=${encodeURIComponent(endVal || startVal)}`;
    }

    try {
        const res = await fetch(url);
        const data = await res.json();
        if (data && data.kpi) {
            interactionData = data;
            renderInteractionsSummary(data);
        }
    } catch (err) {
        console.error('Error loading interaction summary:', err);
    }
}

function changeInteractionRange(rangeKey) {
    currentInteractionRange = rangeKey;

    // Update active pill UI
    document.querySelectorAll('.ia-range-pill').forEach(btn => {
        if (btn.dataset.range === rangeKey) {
            btn.classList.add('active');
        } else {
            btn.classList.remove('active');
        }
    });

    // Clear custom date inputs if not custom
    const sInput = document.getElementById('ia-date-start');
    const eInput = document.getElementById('ia-date-end');
    if (sInput) sInput.value = '';
    if (eInput) eInput.value = '';

    refreshInteractionsData();
}

function applyCustomInteractionDates() {
    const sVal = document.getElementById('ia-date-start')?.value;
    const eVal = document.getElementById('ia-date-end')?.value;
    if (!sVal) {
        showToast('⚠️ Silakan pilih tanggal mulai terlebih dahulu.', 'error');
        return;
    }
    currentInteractionRange = 'custom';
    document.querySelectorAll('.ia-range-pill').forEach(btn => btn.classList.remove('active'));
    refreshInteractionsData();
}

async function toggleExcludeAdmin(checked) {
    try {
        const res = await fetch('/api/interactions/settings', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ exclude_admin: checked })
        });
        const data = await res.json();
        if (data && data.success) {
            showToast(checked ? '🙈 Aksi admin disembunyikan dari metrik' : '👁️ Aksi admin disertakan dalam metrik', 'success');
            refreshInteractionsData();
        }
    } catch (e) {
        console.error('Toggle exclude admin error:', e);
    }
}

// ── Realtime SSE Connection with Polling Fallback ────────────

function initInteractionsSSE() {
    if (interactionSseSource) {
        return; // Already connected or listening
    }

    const connDot = document.getElementById('ia-conn-dot');
    const connLabel = document.getElementById('ia-conn-label');

    if (!window.EventSource) {
        console.warn('EventSource not supported, using polling fallback');
        startInteractionsPollingFallback();
        return;
    }

    try {
        interactionSseSource = new EventSource('/api/interactions/stream');

        interactionSseSource.onopen = () => {
            if (connDot) connDot.style.background = '#10b981';
            if (connLabel) connLabel.textContent = 'Streaming Live (SSE)';
            if (interactionPollingFallbackTimer) {
                clearInterval(interactionPollingFallbackTimer);
                interactionPollingFallbackTimer = null;
            }
        };

        interactionSseSource.onmessage = (e) => {
            if (!e.data) return;
            try {
                const msg = JSON.parse(e.data);
                if (msg.type === 'init') {
                    updateLiveStatsBar(msg.live);
                    renderOnlineUsers(msg.online || []);
                    if (Array.isArray(msg.recent)) {
                        liveFeedEvents = msg.recent.slice(0, 80);
                        renderLiveFeedTable(liveFeedEvents);
                    }
                } else if (msg.type === 'event') {
                    if (msg.event) {
                        handleIncomingLiveEvent(msg.event);
                    }
                    if (msg.live) {
                        updateLiveStatsBar(msg.live);
                    }
                } else if (msg.type === 'heartbeat') {
                    if (msg.live) updateLiveStatsBar(msg.live);
                    if (msg.online) renderOnlineUsers(msg.online);
                }
            } catch (err) {
                console.debug('SSE parse error:', err);
            }
        };

        interactionSseSource.onerror = (err) => {
            if (connDot) connDot.style.background = '#f59e0b';
            if (connLabel) connLabel.textContent = 'Menghubungkan Ulang...';
            // Start polling as fallback
            startInteractionsPollingFallback();
        };
    } catch (err) {
        console.error('SSE initialization error:', err);
        startInteractionsPollingFallback();
    }
}

function startInteractionsPollingFallback() {
    if (interactionPollingFallbackTimer) return;
    interactionPollingFallbackTimer = setInterval(async () => {
        try {
            const lastTs = liveFeedEvents.length > 0 ? liveFeedEvents[0].ts : 0;
            const res = await fetch(`/api/interactions/events?since=${lastTs}&limit=20`);
            const data = await res.json();
            if (data) {
                if (data.live) updateLiveStatsBar(data.live);
                if (data.online) renderOnlineUsers(data.online);
                if (Array.isArray(data.events) && data.events.length > 0) {
                    for (const ev of data.events.reverse()) {
                        handleIncomingLiveEvent(ev);
                    }
                }
            }
        } catch (e) {
            console.debug('Polling error:', e);
        }
    }, 5000);
}

function updateLiveStatsBar(live) {
    if (!live) return;
    const elOnline = document.getElementById('ia-live-online');
    const el15m = document.getElementById('ia-live-15m');
    const elEvm = document.getElementById('ia-live-evm');
    const elBadge = document.getElementById('ia-online-count-badge');

    if (elOnline) elOnline.textContent = live.online_now ?? 0;
    if (el15m) el15m.textContent = live.active_15m ?? 0;
    if (elEvm) elEvm.textContent = live.events_last_minute ?? 0;
    if (elBadge) elBadge.textContent = `${live.online_now ?? 0} Online`;
}

function handleIncomingLiveEvent(evt) {
    // Prepend to memory
    liveFeedEvents.unshift(evt);
    if (liveFeedEvents.length > 100) liveFeedEvents.pop();

    const tbody = document.getElementById('ia-live-tbody');
    if (!tbody) return;

    // If initial loading state is present, remove it
    if (tbody.querySelector('.loading-shimmer')) {
        tbody.innerHTML = '';
    }

    // Create and insert row at top with flash animation
    const tr = createLiveEventRow(evt);
    tr.classList.add('ia-row-new');
    if (tbody.firstChild) {
        tbody.insertBefore(tr, tbody.firstChild);
    } else {
        tbody.appendChild(tr);
    }

    // Keep DOM limited to 60 rows
    while (tbody.children.length > 60) {
        tbody.removeChild(tbody.lastChild);
    }
}

function createLiveEventRow(evt) {
    const tr = document.createElement('tr');

    const who = evt.username ? `@${escapeHtml(evt.username)}` : (evt.first_name ? escapeHtml(evt.first_name) : `ID ${evt.user_id}`);
    const adminTag = evt.is_admin ? '<span style="font-size:10px;color:#a855f7;margin-left:4px;">🛡️admin</span>' : '';
    const targetText = evt.target_label ? `<span style="color:#22d3ee;font-size:11.5px;">${escapeHtml(evt.target_label)}</span>` : '<span style="color:var(--text-muted);font-size:11px;">—</span>';
    const catColor = evt.color || '#6c63ff';

    tr.innerHTML = `
        <td style="font-size:11.5px;color:var(--text-muted);white-space:nowrap;"><code>${escapeHtml(evt.time || '')}</code></td>
        <td>
            <div style="display:flex;align-items:center;gap:6px;">
                <span style="font-weight:700;color:var(--text-primary);font-size:12.5px;">${who}</span>
                ${adminTag}
            </div>
            <div style="font-size:10.5px;color:var(--text-muted);">ID: ${evt.user_id}</div>
        </td>
        <td>
            <span class="badge" style="background:${catColor}20;color:${catColor};border:1px solid ${catColor}40;font-size:11px;">
                ${escapeHtml(evt.category || 'Lainnya')}
            </span>
        </td>
        <td style="font-weight:600;color:var(--text-primary);font-size:12.5px;">
            ${escapeHtml(evt.label || evt.action_key)}
        </td>
        <td>${targetText}</td>
        <td style="text-align:center;">
            <button class="btn btn-secondary btn-sm" style="padding:3px 8px;font-size:11px;" onclick="openUserJourneyModal(${evt.user_id})" title="Buka Rekam Jejak Pelanggan">
                🧭
            </button>
        </td>
    `;
    return tr;
}

function renderLiveFeedTable(events) {
    const tbody = document.getElementById('ia-live-tbody');
    if (!tbody) return;

    if (!events || events.length === 0) {
        tbody.innerHTML = '<tr><td colspan="6" class="ia-empty-state">Menunggu interaksi masuk dari pembeli di bot store...</td></tr>';
        return;
    }

    tbody.innerHTML = '';
    const filtered = liveFeedFilterQuery
        ? events.filter(e => {
            const q = liveFeedFilterQuery.toLowerCase();
            return (e.username || '').toLowerCase().includes(q) ||
                   (e.first_name || '').toLowerCase().includes(q) ||
                   (e.label || '').toLowerCase().includes(q) ||
                   (e.target_label || '').toLowerCase().includes(q) ||
                   String(e.user_id).includes(q);
        })
        : events;

    for (const evt of filtered.slice(0, 50)) {
        tbody.appendChild(createLiveEventRow(evt));
    }
}

function filterLiveFeed(query) {
    liveFeedFilterQuery = (query || '').trim();
    renderLiveFeedTable(liveFeedEvents);
}

function clearLiveFeedDisplay() {
    liveFeedEvents = [];
    renderLiveFeedTable([]);
}

function renderOnlineUsers(users) {
    const container = document.getElementById('ia-online-list');
    if (!container) return;

    if (!users || users.length === 0) {
        container.innerHTML = '<div class="ia-empty-state">Belum ada pembeli aktif saat ini.</div>';
        return;
    }

    container.innerHTML = users.map(u => {
        const who = u.username ? `@${escapeHtml(u.username)}` : (u.first_name ? escapeHtml(u.first_name) : `ID ${u.user_id}`);
        const initial = (u.username || u.first_name || 'U').charAt(0).toUpperCase();
        const agoText = u.ago < 60 ? `${u.ago}d lalu` : (u.ago < 3600 ? `${Math.floor(u.ago / 60)}m lalu` : `${Math.floor(u.ago / 3600)}j lalu`);
        const target = u.last_target ? ` → <span style="color:#22d3ee;">${escapeHtml(u.last_target)}</span>` : '';

        return `
            <div class="ia-online-item" onclick="openUserJourneyModal(${u.user_id})" style="cursor:pointer;" title="Klik untuk lihat jejak">
                <div class="ia-user-chip">
                    <div class="ia-user-avatar">${initial}</div>
                    <div class="ia-user-meta">
                        <div class="ia-user-name">${who}</div>
                        <div class="ia-user-sub">${escapeHtml(u.last_label || '')}${target}</div>
                    </div>
                </div>
                <div style="font-size:11px;color:var(--text-muted);white-space:nowrap;text-align:right;">
                    <span style="color:#10b981;">●</span> ${agoText}
                </div>
            </div>
        `;
    }).join('');
}

// ── Render Summary Metrics & Charts ─────────────────────────

function renderInteractionsSummary(data) {
    const k = data.kpi || {};
    const prev = data.previous || {};
    const o = data.orders || {};

    // 1. KPI Cards
    const elTotal = document.getElementById('ia-kpi-total');
    const elTotalDelta = document.getElementById('ia-kpi-total-delta');
    const elAvgAction = document.getElementById('ia-kpi-avg-action');
    if (elTotal) elTotal.textContent = (k.total_interactions || 0).toLocaleString();
    if (elAvgAction) elAvgAction.textContent = `Rata-rata ${k.avg_actions_per_user || 0} aksi / pembeli`;
    if (elTotalDelta) {
        if (prev.total_delta != null) {
            elTotalDelta.className = prev.total_delta >= 0 ? 'stat-trend-badge up' : 'stat-trend-badge down';
            elTotalDelta.textContent = (prev.total_delta >= 0 ? '📈 +' : '📉 ') + prev.total_delta + '%';
        } else {
            elTotalDelta.className = 'stat-trend-badge neutral';
            elTotalDelta.textContent = 'Periode Ini';
        }
    }

    const elUsers = document.getElementById('ia-kpi-users');
    const elUsersDelta = document.getElementById('ia-kpi-users-delta');
    const elNewReturn = document.getElementById('ia-kpi-new-vs-return');
    if (elUsers) elUsers.textContent = (k.unique_users || 0).toLocaleString();
    if (elNewReturn) elNewReturn.textContent = `${k.new_users || 0} Baru • ${k.returning_users || 0} Kembali`;
    if (elUsersDelta) {
        if (prev.unique_delta != null) {
            elUsersDelta.className = prev.unique_delta >= 0 ? 'stat-trend-badge up' : 'stat-trend-badge down';
            elUsersDelta.textContent = (prev.unique_delta >= 0 ? '📈 +' : '📉 ') + prev.unique_delta + '%';
        } else {
            elUsersDelta.className = 'stat-trend-badge neutral';
            elUsersDelta.textContent = 'Periode Ini';
        }
    }

    const elDuration = document.getElementById('ia-kpi-duration');
    const elSessions = document.getElementById('ia-kpi-sessions');
    const elBounce = document.getElementById('ia-kpi-bounce');
    if (elDuration) elDuration.textContent = k.avg_session_label || '0d';
    if (elSessions) elSessions.textContent = `${(k.sessions || 0).toLocaleString()} Total Sesi Pengunjung`;
    if (elBounce) elBounce.textContent = `Bounce ${k.bounce_rate || 0}%`;

    const elCheckoutRate = document.getElementById('ia-kpi-checkout-rate');
    if (elCheckoutRate) elCheckoutRate.textContent = `${k.checkout_rate || 0}%`;

    const elPaymentRate = document.getElementById('ia-kpi-payment-rate');
    const elBuyerCount = document.getElementById('ia-kpi-buyer-count');
    const elBuyerSub = document.getElementById('ia-kpi-buyer-sub');
    if (elPaymentRate) elPaymentRate.textContent = `${k.payment_rate || 0}%`;
    if (elBuyerCount) elBuyerCount.textContent = `${o.delivered_customers || 0} Pembeli Sukses`;
    if (elBuyerSub) elBuyerSub.textContent = `${o.delivered || 0} order terkirim (${k.buyer_conversion || 0}% conversion)`;

    const elPeakHour = document.getElementById('ia-kpi-peak-hour');
    const elPeakDay = document.getElementById('ia-kpi-peak-day');
    if (elPeakHour) elPeakHour.textContent = k.peak_hour_label ? `${k.peak_hour_label} WIB` : '—';
    if (elPeakDay) elPeakDay.textContent = `Hari Tersibuk: ${k.peak_day || '—'}`;

    // Admin checkbox state sync
    const toggleAdmin = document.getElementById('ia-toggle-admin');
    if (toggleAdmin && data.exclude_admin !== undefined) {
        toggleAdmin.checked = !!data.exclude_admin;
    }

    // 2. Timeline Chart
    renderTimelineChart(data.timeline);

    // 3. Feature Share Donut + Table
    renderFeatureDonutAndTable(data.features, data.categories);

    // 4. Visual Funnel Steps
    renderFunnelSteps(data.funnel);

    // 5. Top Products Table
    renderTopProductsTable(data.top_products);

    // 6. Heatmap Matrix
    renderHeatmapMatrix(data.heatmap, data.day_names);

    // 7. Top Active Buyers Table
    renderTopUsersTable(data.top_users);
}

function renderTimelineChart(timeline) {
    const ctx = document.getElementById('iaTimelineChart');
    if (!ctx) return;

    if (interactionTimelineChart) {
        interactionTimelineChart.destroy();
        interactionTimelineChart = null;
    }

    const subEl = document.getElementById('ia-timeline-sub');
    if (subEl && timeline && timeline.granularity) {
        subEl.textContent = `Interval waktu: ${timeline.granularity} • fluktuasi total aksi & pengunjung unik`;
    }

    const labels = timeline ? timeline.labels : [];
    const interactions = timeline ? timeline.interactions : [];
    const users = timeline ? timeline.users : [];

    const t = getAuroraChartPalette();
    interactionTimelineChart = new Chart(ctx, {
        type: 'line',
        data: {
            labels: labels,
            datasets: [
                {
                    label: 'Aksi Interaksi',
                    data: interactions,
                    borderColor: t.cyan,
                    backgroundColor: 'rgba(56, 189, 248, 0.14)',
                    fill: true,
                    tension: 0.38,
                    borderWidth: 2.2,
                    pointRadius: 0,
                    pointHitRadius: 18,
                    pointHoverRadius: 5,
                    pointBackgroundColor: t.cyan,
                },
                {
                    label: 'Pengunjung Unik',
                    data: users,
                    borderColor: t.accent,
                    backgroundColor: 'rgba(59, 130, 246, 0.14)',
                    fill: true,
                    tension: 0.38,
                    borderWidth: 2,
                    pointRadius: 0,
                    pointHitRadius: 18,
                    pointHoverRadius: 5,
                    pointBackgroundColor: t.accent,
                }
            ]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            interaction: {
                mode: 'index',
                intersect: false,
            },
            plugins: {
                legend: { display: false },
                tooltip: {
                    backgroundColor: t.tooltipBg,
                    titleColor: t.tooltipTitle,
                    bodyColor: t.tooltipBody,
                    borderColor: t.tooltipBorder,
                    borderWidth: 1,
                    padding: 10,
                    cornerRadius: 10,
                    usePointStyle: true,
                }
            },
            scales: {
                x: {
                    border: { display: false },
                    grid: { display: false },
                    ticks: {
                        color: t.text,
                        font: { family: "'Inter', sans-serif", size: 10.5 },
                        maxRotation: 0,
                        autoSkip: true,
                        maxTicksLimit: 7,
                        padding: 8,
                    }
                },
                y: {
                    beginAtZero: true,
                    suggestedMax: 10,
                    border: { display: false },
                    grid: { color: t.grid, tickLength: 0 },
                    ticks: {
                        color: t.text,
                        maxTicksLimit: 5,
                        padding: 8,
                        font: { family: "'JetBrains Mono', monospace", size: 10.5 },
                        precision: 0,
                    }
                }
            }
        }
    });
}

function renderFeatureDonutAndTable(features, categories) {
    // 1. Donut Chart
    const ctx = document.getElementById('iaFeatureDonutChart');
    if (ctx) {
        if (interactionFeatureDonutChart) {
            interactionFeatureDonutChart.destroy();
            interactionFeatureDonutChart = null;
        }

        const t = getAuroraChartPalette();
        const cats = categories || [];
        const labels = cats.map(c => c.category);
        const dataVals = cats.map(c => c.count);
        const bgColors = cats.map(c => c.color || t.accent);

        interactionFeatureDonutChart = new Chart(ctx, {
            type: 'doughnut',
            data: {
                labels: labels,
                datasets: [{
                    data: dataVals.length > 0 ? dataVals : [1],
                    backgroundColor: dataVals.length > 0 ? bgColors : [t.emptyDonut],
                    borderColor: t.donutBorder,
                    borderWidth: 2,
                    borderRadius: 5,
                    spacing: 2,
                    hoverOffset: 4,
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                cutout: '76%',
                plugins: {
                    legend: { display: false },
                    tooltip: {
                        backgroundColor: t.tooltipBg,
                        titleColor: t.tooltipTitle,
                        bodyColor: t.tooltipBody,
                        borderColor: t.tooltipBorder,
                        borderWidth: 1,
                        padding: 8,
                        cornerRadius: 10,
                    }
                }
            }
        });
    }

    // 2. Top 3 Feature Pills
    const topListEl = document.getElementById('ia-feature-top-list');
    if (topListEl) {
        if (!features || features.length === 0) {
            topListEl.innerHTML = '<span style="color:var(--text-muted);font-size:12px;">Belum ada aksi terekam</span>';
        } else {
            topListEl.innerHTML = features.slice(0, 4).map(f => `
                <div class="ia-feature-top-item">
                    <div style="display:flex;align-items:center;gap:6px;min-width:0;">
                        <span style="width:8px;height:8px;border-radius:2px;background:${f.color || '#22d3ee'};display:inline-block;flex-shrink:0;"></span>
                        <span style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-weight:600;color:var(--text-primary);">${escapeHtml(f.label)}</span>
                    </div>
                    <span style="font-weight:800;color:#22d3ee;font-size:12px;margin-left:8px;">${f.share}%</span>
                </div>
            `).join('');
        }
    }

    // 3. Feature Table
    const tbody = document.getElementById('ia-features-tbody');
    if (tbody) {
        if (!features || features.length === 0) {
            tbody.innerHTML = '<tr><td colspan="4" class="ia-empty-state">Belum ada data fitur</td></tr>';
            return;
        }

        tbody.innerHTML = features.map(f => `
            <tr>
                <td style="font-weight:600;color:var(--text-primary);">${escapeHtml(f.label)}</td>
                <td><span class="badge" style="background:${f.color || '#6c63ff'}20;color:${f.color || '#6c63ff'};border:1px solid ${f.color || '#6c63ff'}40;font-size:10.5px;">${escapeHtml(f.category)}</span></td>
                <td style="text-align:right;font-weight:700;">${(f.count || 0).toLocaleString()}</td>
                <td style="text-align:right;font-weight:800;color:#22d3ee;">${f.share || 0}%</td>
            </tr>
        `).join('');
    }
}

function renderFunnelSteps(funnel) {
    const container = document.getElementById('ia-funnel-steps');
    if (!container) return;

    if (!funnel || funnel.length === 0) {
        container.innerHTML = '<div class="ia-empty-state">Belum ada pengunjung pada rentang ini.</div>';
        return;
    }

    const colors = ['#6c63ff', '#22d3ee', '#38bdf8', '#f97316', '#eab308', '#10b981', '#34d399'];

    // Find highest drop-off
    let worstDropIdx = -1;
    let worstDropVal = 0;
    for (let i = 0; i < funnel.length - 1; i++) {
        const curr = funnel[i].users;
        const next = funnel[i + 1].users;
        if (curr > 0) {
            const drop = ((curr - next) / curr) * 100;
            if (drop > worstDropVal) {
                worstDropVal = drop;
                worstDropIdx = i;
            }
        }
    }

    const badgeDropEl = document.getElementById('ia-funnel-drop-badge');
    if (badgeDropEl && worstDropIdx >= 0) {
        badgeDropEl.textContent = `Titik Bocor Utama: ${funnel[worstDropIdx].label} → ${funnel[worstDropIdx + 1].label} (-${Math.round(worstDropVal)}%)`;
    }

    container.innerHTML = funnel.map((st, i) => {
        const color = colors[i % colors.length];
        const stepConv = st.step_conversion != null ? `<span style="color:#10b981;font-weight:700;">${st.step_conversion}% lanjut</span>` : '<span style="color:var(--text-muted);">Awal</span>';
        const isWorstDrop = i === worstDropIdx;
        const dropBadge = isWorstDrop ? '<span style="color:#f43f5e;font-size:10.5px;margin-left:6px;font-weight:700;">⚠️ Titik Drop Terbesar</span>' : '';

        return `
            <div class="ia-funnel-step">
                <div class="ia-funnel-lbl">
                    <span>${escapeHtml(st.label)}</span>
                    ${dropBadge}
                </div>
                <div class="ia-funnel-bar-bg">
                    <div class="ia-funnel-bar-fill" style="width:${Math.max(2, st.pct_of_top)}%;background:linear-gradient(90deg, ${color}, ${color}dd);"></div>
                </div>
                <div class="ia-funnel-count">${(st.users || 0).toLocaleString()} org <span style="font-size:11px;color:var(--text-muted);font-weight:500;">(${st.pct_of_top}%)</span></div>
                <div class="ia-funnel-drop">${stepConv}</div>
            </div>
        `;
    }).join('');
}

function renderTopProductsTable(products) {
    const tbody = document.getElementById('ia-top-products-tbody');
    if (!tbody) return;

    if (!products || products.length === 0) {
        tbody.innerHTML = '<tr><td colspan="6" class="ia-empty-state">Belum ada produk yang dilihat pembeli pada rentang ini.</td></tr>';
        return;
    }

    tbody.innerHTML = products.map((p, i) => {
        const stockBadge = (p.stock !== null && p.stock !== undefined)
            ? (p.stock > 0 ? `<span class="badge badge-success" style="font-size:11px;">${p.stock}</span>` : '<span class="badge badge-failed" style="font-size:11px;">Habis</span>')
            : '<span style="color:var(--text-muted);">—</span>';

        const notifyTag = p.notify_requests > 0
            ? `<span class="badge badge-pending" style="font-size:10.5px;">🔔 ${p.notify_requests}</span>`
            : '<span style="color:var(--text-muted);font-size:11px;">—</span>';

        return `
            <tr>
                <td>
                    <div style="font-weight:700;color:var(--text-primary);font-size:12.5px;">${escapeHtml(p.name)}</div>
                    <div style="font-size:11px;color:var(--text-muted);">ID #${p.product_id || '—'}</div>
                </td>
                <td style="text-align:center;">${stockBadge}</td>
                <td style="text-align:right;font-weight:700;">${(p.views || 0).toLocaleString()} <span style="font-size:11px;color:var(--text-muted);">(${p.viewers || 0} org)</span></td>
                <td style="text-align:right;font-weight:700;color:#f97316;">${(p.checkouts || 0).toLocaleString()}</td>
                <td style="text-align:right;font-weight:800;color:#34d399;">${p.conversion || 0}%</td>
                <td style="text-align:center;">${notifyTag}</td>
            </tr>
        `;
    }).join('');
}

function renderHeatmapMatrix(heatmap, dayNames) {
    const container = document.getElementById('ia-heatmap-matrix');
    if (!container) return;

    if (!heatmap || heatmap.length === 0) {
        container.innerHTML = '<div class="ia-empty-state">Belum ada data matriks jam ramai.</div>';
        return;
    }

    // Find max value in matrix for relative coloring
    let maxVal = 1;
    for (const row of heatmap) {
        for (const val of row) {
            if (val > maxVal) maxVal = val;
        }
    }

    let html = '';
    // Header row (24 hours)
    html += '<div class="ia-hm-header"></div>';
    for (let h = 0; h < 24; h++) {
        html += `<div class="ia-hm-header">${h}</div>`;
    }

    // Days in natural Monday-Sunday sequence
    const dayIndices = [1, 2, 3, 4, 5, 6, 0];
    const days = dayNames || ['Min', 'Sen', 'Sel', 'Rab', 'Kam', 'Jum', 'Sab'];

    for (const di of dayIndices) {
        html += `<div class="ia-hm-day">${days[di]}</div>`;
        const row = heatmap[di] || [];
        for (let h = 0; h < 24; h++) {
            const cnt = row[h] || 0;
            let lvl = 0;
            if (cnt > 0) {
                const ratio = cnt / maxVal;
                if (ratio >= 0.75) lvl = 4;
                else if (ratio >= 0.45) lvl = 3;
                else if (ratio >= 0.2) lvl = 2;
                else lvl = 1;
            }
            const tip = `${days[di]} ${String(h).padStart(2, '0')}:00 WIB — ${cnt} interaksi`;
            html += `<div class="ia-hm-cell lvl-${lvl}" title="${tip}"></div>`;
        }
    }

    container.innerHTML = html;
}

function renderTopUsersTable(users) {
    const tbody = document.getElementById('ia-top-users-tbody');
    if (!tbody) return;

    if (!users || users.length === 0) {
        tbody.innerHTML = '<tr><td colspan="7" class="ia-empty-state">Belum ada pembeli aktif pada rentang ini.</td></tr>';
        return;
    }

    tbody.innerHTML = users.map(u => {
        const who = u.username ? `@${escapeHtml(u.username)}` : (u.first_name ? escapeHtml(u.first_name) : `ID ${u.user_id}`);
        const adminTag = u.is_admin ? '<span style="font-size:10px;color:#a855f7;margin-left:4px;">🛡️admin</span>' : '';

        return `
            <tr>
                <td>
                    <div style="font-weight:700;color:var(--text-primary);font-size:12.5px;">
                        ${who}
                        ${adminTag}
                    </div>
                    <div style="font-size:11px;color:var(--text-muted);">${escapeHtml(u.first_name || '')}</div>
                </td>
                <td><code>${u.user_id}</code></td>
                <td style="text-align:right;font-weight:800;color:#22d3ee;">${(u.interactions || 0).toLocaleString()}×</td>
                <td><span class="badge badge-accent" style="font-size:11px;">${escapeHtml(u.deepest_stage_label || '—')}</span></td>
                <td style="text-align:right;font-weight:700;color:#10b981;">$${(u.total_spent || 0).toFixed(2)} <span style="font-size:11px;color:var(--text-muted);">(${u.total_orders || 0} ord)</span></td>
                <td style="font-size:11.5px;color:var(--text-muted);">${escapeHtml(u.last_seen || '—')}</td>
                <td style="text-align:center;">
                    <button class="btn btn-secondary btn-sm" onclick="openUserJourneyModal(${u.user_id})" style="padding:4px 10px;font-size:11.5px;">
                        🧭 Lihat Jejak
                    </button>
                </td>
            </tr>
        `;
    }).join('');
}

// ── Customer Journey Modal ───────────────────────────────────

async function openUserJourneyModal(userId) {
    const modal = document.getElementById('modal-user-journey');
    if (!modal) return;

    modal.classList.add('active');

    const elName = document.getElementById('uj-name');
    const elInfo = document.getElementById('uj-id-info');
    const elAvatar = document.getElementById('uj-avatar');
    const elStatus = document.getElementById('uj-status-badge');
    const elTotal = document.getElementById('uj-total-actions');
    const elStage = document.getElementById('uj-deepest-stage');
    const elOrders = document.getElementById('uj-total-orders');
    const elSpent = document.getElementById('uj-total-spent');
    const elBal = document.getElementById('uj-balance');
    const elFav = document.getElementById('uj-favorites');
    const elTrack = document.getElementById('uj-timeline-track');

    if (elName) elName.textContent = 'Memuat Jejak Pelanggan...';
    if (elTrack) elTrack.innerHTML = '<div class="loading-shimmer" style="padding:20px;">Mengambil data timeline aktivitas...</div>';

    try {
        const res = await fetch(`/api/interactions/user/${userId}`);
        const data = await res.json();
        if (!data || data.error) {
            if (elTrack) elTrack.innerHTML = `<div class="ia-empty-state">Gagal memuat rekam jejak: ${data?.error || 'Unknown'}</div>`;
            return;
        }

        const who = data.username ? `@${escapeHtml(data.username)}` : (data.first_name ? escapeHtml(data.first_name) : `ID ${data.user_id}`);
        if (elName) elName.textContent = who;
        if (elInfo) elInfo.textContent = `ID: ${data.user_id} • Bergabung: ${data.joined_at || data.first_seen || '—'}`;
        if (elAvatar) elAvatar.textContent = (data.username || data.first_name || 'U').charAt(0).toUpperCase();

        if (elStatus) {
            elStatus.className = data.online ? 'badge badge-success' : 'badge';
            elStatus.textContent = data.online ? '🟢 Online' : '⚪ Offline';
        }

        if (elTotal) elTotal.textContent = (data.total_interactions || 0).toLocaleString();
        if (elStage) elStage.textContent = data.deepest_stage_label || '—';
        if (elOrders) elOrders.textContent = (data.total_orders || 0).toLocaleString();
        if (elSpent) elSpent.textContent = `$${(data.total_spent || 0).toFixed(2)}`;
        if (elBal) elBal.textContent = formatRupiah ? formatRupiah(data.balance || 0) : `Rp ${(data.balance || 0).toLocaleString()}`;

        if (elFav) {
            if (!data.favorites || data.favorites.length === 0) {
                elFav.innerHTML = '<span style="color:var(--text-muted);font-size:11px;">Belum ada fitur favorit</span>';
            } else {
                elFav.innerHTML = data.favorites.map(f => `
                    <span class="badge" style="background:var(--aurora-surface-subtle);color:var(--aurora-text);border:1px solid var(--aurora-border);font-size:11px;">
                        ${escapeHtml(f.label)} (${f.count}×)
                    </span>
                `).join('');
            }
        }

        if (elTrack) {
            if (!data.events || data.events.length === 0) {
                elTrack.innerHTML = '<div class="ia-empty-state">Belum ada riwayat aktivitas untuk pelanggan ini.</div>';
                return;
            }

            elTrack.innerHTML = data.events.map(ev => {
                const dotColor = ev.color || '#6c63ff';
                const targetText = ev.target_label ? `<div class="ia-tl-target">→ ${escapeHtml(ev.target_label)}</div>` : '';

                return `
                    <div class="ia-tl-item">
                        <div class="ia-tl-dot" style="color:${dotColor};"></div>
                        <div class="ia-tl-content">
                            <div>
                                <div class="ia-tl-title">${escapeHtml(ev.label || ev.action_key)}</div>
                                ${targetText}
                            </div>
                            <div class="ia-tl-time">${ev.date || ''} <b>${ev.time || ''}</b></div>
                        </div>
                    </div>
                `;
            }).join('');
        }
    } catch (err) {
        console.error('Error opening user journey:', err);
        if (elTrack) elTrack.innerHTML = '<div class="ia-empty-state">Terjadi kesalahan saat memuat rekam jejak.</div>';
    }
}

// ── Export CSV Handler ───────────────────────────────────────

function exportInteractionsCSV() {
    let url = `/api/interactions/export?range=${encodeURIComponent(currentInteractionRange)}`;
    const startVal = document.getElementById('ia-date-start')?.value;
    const endVal = document.getElementById('ia-date-end')?.value;
    if (currentInteractionRange === 'custom' && startVal) {
        url = `/api/interactions/export?start=${encodeURIComponent(startVal)}&end=${encodeURIComponent(endVal || startVal)}`;
    }
    showToast('📥 Mengunduh file log interaksi pembeli (CSV)...', 'info');
    window.location.href = url;
}


// ─────────────────────────────────────────────────────────────────────────────
// 9. BLAZE OTT SHOP INTEGRATION HANDLERS
// ─────────────────────────────────────────────────────────────────────────────

async function syncBlaze() {
    showToast('🔥 Menjalankan sinkronisasi katalog Blaze OTT Shop...');
    const res = await fetchAPI('sync/blaze', { method: 'POST' });
    if (res && res.success) {
        showToast(`✅ Blaze OTT: ${res.synced_products} produk disinkronkan ($${(res.balance || 0).toFixed(2)})`);
        await loadOverview();
        await loadProducts();
        await loadSuppliers();
    } else {
        showToast(`❌ Blaze OTT sync error: ${res?.error || 'Gagal sinkron'}`, 'error');
    }
}

async function saveBlazeKey() {
    const input = document.getElementById('input-api-key-blaze');
    const key = (input ? input.value : '').trim();
    if (!key) {
        showToast('⚠️ Masukkan API Key Blaze OTT Shop (blaze_sk__...)', 'error');
        return;
    }
    const btn = document.getElementById('btn-save-key-blaze');
    if (btn) btn.disabled = true;

    const res = await fetchAPI('settings/blaze_key', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ api_key: key })
    });

    if (btn) btn.disabled = false;
    if (res && res.success) {
        showToast(res.msg || '✅ API Key Blaze OTT Shop berhasil disimpan!');
        await loadOverview();
    } else {
        showToast(`❌ Gagal: ${res?.error || 'Unknown error'}`, 'error');
    }
}

// ─────────────────────────────────────────────────────────────────────────────
// 10. SMART MULTI-SUPPLIER ROUTER & DYNAMIC FAILOVER
// ─────────────────────────────────────────────────────────────────────────────

let cachedRouterClusters = [];

async function loadSmartRouter() {
    const container = document.getElementById('router-clusters-container');
    if (container) {
        container.innerHTML = '<div class="loading-shimmer" style="padding:24px; text-align:center;">Menganalisis klaster produk dan perbandingan harga modal antar-supplier...</div>';
    }

    const data = await fetchAPI('router/clusters');
    if (!data || !data.success) {
        if (container) container.innerHTML = '<div class="ia-empty-state">Gagal memuat data Smart Router.</div>';
        return;
    }

    cachedRouterClusters = data.clusters || [];
    renderSmartRouter(data);
}

function renderSmartRouter(data) {
    const clusters = data.clusters || [];
    const isEnabled = data.smart_routing_enabled;
    const failovers = data.recent_failovers || [];

    // 1. Update Mode Badge & Toggle Button
    const badgeMode = document.getElementById('badge-router-mode');
    const btnToggle = document.getElementById('btn-toggle-router');
    if (badgeMode) {
        badgeMode.className = isEnabled ? 'badge badge-success' : 'badge badge-secondary';
        badgeMode.textContent = isEnabled ? '🟢 Aktif' : '⚪ Nonaktif';
    }
    if (btnToggle) {
        btnToggle.textContent = isEnabled ? '⏸️ Nonaktifkan Auto-Routing' : '▶️ Aktifkan Auto-Routing';
    }

    // 2. Count Metrics
    const multiSupClusters = clusters.filter(c => c.is_multi_supplier);
    let activeCheapestCount = 0;
    let standbyCount = 0;

    clusters.forEach(c => {
        (c.items || []).forEach(item => {
            if (item.enabled) activeCheapestCount++;
            else if (item.stock > 0) standbyCount++;
        });
    });

    const elClusters = document.getElementById('router-stat-clusters');
    const elActive = document.getElementById('router-stat-active');
    const elStandby = document.getElementById('router-stat-standby');
    const elFailovers = document.getElementById('router-stat-failovers');

    if (elClusters) elClusters.textContent = `${multiSupClusters.length} Grup Multi-Supplier`;
    if (elActive) elActive.textContent = `${activeCheapestCount} Produk`;
    if (elStandby) elStandby.textContent = `${standbyCount} Cadangan`;
    if (elFailovers) elFailovers.textContent = `${failovers.length} Aksi`;

    // 3. Render Clusters Container
    const container = document.getElementById('router-clusters-container');
    if (!container) return;

    if (clusters.length === 0) {
        container.innerHTML = '<div class="ia-empty-state">Belum ada katalog produk untuk dikelompokkan.</div>';
        return;
    }

    const supplierBadges = {
        blaze_ott: { name: 'Blaze OTT Shop', color: '#ff5722', bg: 'rgba(255, 87, 34, 0.15)', icon: '🔥' },
        prime_digital: { name: 'Prime Digital', color: '#a855f7', bg: 'rgba(168, 85, 247, 0.15)', icon: '⚡' },
        digitalcore: { name: 'DigitalCore', color: '#38bdf8', bg: 'rgba(56, 189, 248, 0.15)', icon: '🌐' },
        nexvora: { name: 'Nexvora Digital', color: '#34d399', bg: 'rgba(16, 185, 129, 0.15)', icon: '🌐' },
        nanolaroma: { name: 'Nanolaroma Store', color: '#f472b6', bg: 'rgba(236, 72, 153, 0.15)', icon: '🌸' },
    };

    let html = '';

    // Show failover notification banner if recent failover actions occurred
    if (failovers.length > 0) {
        html += `
            <div style="background: rgba(244, 114, 182, 0.08); border: 1px solid rgba(244, 114, 182, 0.3); border-radius: 10px; padding: 14px 16px; margin-bottom: 20px;">
                <div style="font-size: 13px; font-weight: 700; color: #f472b6; margin-bottom: 6px; display: flex; align-items: center; gap: 8px;">
                    <span>🛡️ Riwayat Pengalihan Otomatis (Auto-Failover Aktif):</span>
                </div>
                <div style="font-size: 12px; color: #cbd5e1; line-height: 1.6; display: flex; flex-direction: column; gap: 6px;">
                    ${failovers.slice(0, 5).map(f => {
                        const timeStr = f.timestamp || f.time || 'Baru saja';
                        const noteStr = f.note || f.reason || (f.product_name ? `${f.product_name}: Dialihkan` : 'Pengalihan otomatis aktif');
                        const supStr = f.new_supplier || f.winner_supplier || '';
                        const supBadge = supStr ? ` (Beralih ke <b>${escapeHtml(supStr)}</b>)` : '';
                        return `<div style="background: var(--aurora-surface-subtle); padding: 7px 12px; border-radius: 6px; border-left: 3px solid #f472b6;">• <b>${escapeHtml(timeStr)}</b>: ${escapeHtml(noteStr)}${supBadge}</div>`;
                    }).join('')}
                </div>
            </div>
        `;
    }

    html += `<div style="display: flex; flex-direction: column; gap: 14px;">`;

    clusters.forEach(c => {
        const isMulti = c.is_multi_supplier;
        const items = c.items || [];
        const activeItem = items.find(i => i.enabled) || items[0];

        html += `
            <div class="router-cluster-card ${isMulti ? 'is-multi' : ''}" style="background: var(--bg-card); border: 1px solid ${isMulti ? 'rgba(56, 189, 248, 0.35)' : 'var(--border)'}; border-radius: 12px; padding: 16px 18px; box-shadow: 0 4px 12px rgba(0,0,0,0.15);">
                <div style="display: flex; justify-content: space-between; align-items: flex-start; flex-wrap: wrap; gap: 10px; margin-bottom: 12px; border-bottom: 1px solid var(--aurora-border); padding-bottom: 10px;">
                    <div>
                        <div style="display: flex; align-items: center; gap: 8px;">
                            <span style="font-size: 15px; font-weight: 700; color: var(--aurora-text);">${escapeHtml(c.title)}</span>
                            ${isMulti ? `<span class="badge" style="background: rgba(34, 211, 238, 0.15); color: #22d3ee; border: 1px solid rgba(34, 211, 238, 0.3); font-size: 10px; font-weight: 700;">🔄 Multi-Supplier (${c.total_variants} Opsi)</span>` : '<span class="badge" style="background: rgba(148, 163, 184, 0.1); color: #94a3b8; font-size: 10px;">Single Supplier</span>'}
                        </div>
                        <div style="font-size: 11.5px; color: var(--text-muted); margin-top: 3px;">
                            Master Key: <code>${escapeHtml(c.cluster_key)}</code> • Terhubung: ${c.suppliers.map(s => (supplierBadges[s]?.name || s)).join(', ')}
                        </div>
                    </div>
                    <div>
                        <span style="font-size: 11.5px; color: #94a3b8;">Harga Jual Toko:</span>
                        <b style="font-size: 13.5px; color: #34d399; margin-left: 4px;">Rp ${(Math.round((activeItem?.our_price || 0) * (currentUsdRate || 16300))).toLocaleString('id-ID')}</b>
                        <span style="font-size: 11px; color: var(--text-muted);">($${(activeItem?.our_price || 0).toFixed(2)})</span>
                    </div>
                </div>

                <div class="router-variants-table-wrap" style="overflow-x: auto;">
                    <table class="table" style="width: 100%; font-size: 12px; margin: 0;">
                        <thead>
                            <tr style="color: var(--text-muted); border-bottom: 1px solid var(--aurora-border);">
                                <th style="text-align: left; padding: 6px 10px;">Mitra Supplier</th>
                                <th style="text-align: left; padding: 6px 10px;">Nama Varian di Supplier</th>
                                <th style="text-align: right; padding: 6px 10px;">Modal HPP ($)</th>
                                <th style="text-align: right; padding: 6px 10px;">Selisih Modal</th>
                                <th style="text-align: center; padding: 6px 10px;">Stok</th>
                                <th style="text-align: right; padding: 6px 10px;">Status Smart Router</th>
                            </tr>
                        </thead>
                        <tbody>
                            ${items.map(item => {
                                const supInfo = supplierBadges[item.supplier_id] || { name: item.supplier_name, color: '#94a3b8', bg: 'rgba(255,255,255,0.05)', icon: '📦' };
                                const isCheapest = item.role === 'active_cheapest';
                                const isOos = item.stock <= 0;

                                let badgeHtml = '';
                                if (item.enabled) {
                                    if (isCheapest) {
                                        badgeHtml = '<span class="badge badge-success" style="font-size: 10.5px; font-weight: 700;">⭐ UTAMA: TERMURAH (Aktif)</span>';
                                    } else {
                                        badgeHtml = '<span class="badge badge-warning" style="font-size: 10.5px; font-weight: 700;">🔄 FAILOVER PENGGANTI (Aktif)</span>';
                                    }
                                } else if (isOos) {
                                    badgeHtml = '<span class="badge badge-danger" style="font-size: 10.5px; opacity: 0.7;">❌ Stok Kosong (Dialihkan)</span>';
                                } else {
                                    badgeHtml = '<span class="badge" style="background: rgba(251, 191, 36, 0.12); color: #fbbf24; border: 1px solid rgba(251, 191, 36, 0.25); font-size: 10.5px;">⏸️ Standby Cadangan</span>';
                                }

                                const diffText = item.price_diff > 0 ? `+ $${item.price_diff.toFixed(2)}` : (item.price_diff === 0 ? 'Harga Terendah' : `- $${Math.abs(item.price_diff).toFixed(2)}`);
                                const diffColor = item.price_diff > 0 ? '#fb7185' : '#34d399';

                                return `
                                    <tr style="${item.enabled ? 'background: rgba(16, 185, 129, 0.05);' : ''}">
                                        <td style="padding: 8px 10px;">
                                            <span class="badge" style="background: ${supInfo.bg}; color: ${supInfo.color}; border: 1px solid ${supInfo.color}35; font-size: 11px; font-weight: 600;">
                                                ${supInfo.icon} ${supInfo.name}
                                            </span>
                                        </td>
                                        <td style="padding: 8px 10px; font-weight: 600; color: ${item.enabled ? '#fff' : 'var(--text-muted)'};">
                                            ${escapeHtml(item.name)}
                                        </td>
                                        <td style="padding: 8px 10px; text-align: right; font-weight: 700; color: var(--aurora-text);">
                                            $${item.supplier_price.toFixed(2)}
                                        </td>
                                        <td style="padding: 8px 10px; text-align: right; font-size: 11px; font-weight: 600; color: ${diffColor};">
                                            ${diffText}
                                        </td>
                                        <td style="padding: 8px 10px; text-align: center;">
                                            ${item.stock > 0 ? `<span style="color: #34d399; font-weight: 700;">${item.stock}</span>` : '<span style="color: #ef4444; font-weight: 700;">0 (Habis)</span>'}
                                        </td>
                                        <td style="padding: 8px 10px; text-align: right;">
                                            ${badgeHtml}
                                        </td>
                                    </tr>
                                `;
                            }).join('')}
                        </tbody>
                    </table>
                </div>
            </div>
        `;
    });

    html += `</div>`;
    container.innerHTML = html;
}

async function toggleSmartRouting() {
    showToast('⚙️ Memperbarui pengaturan Smart Router...');
    const res = await fetchAPI('router/toggle', { method: 'POST' });
    if (res && res.success) {
        showToast(res.message || 'Pengaturan berhasil diperbarui!');
        await loadSmartRouter();
        await loadProducts();
    } else {
        showToast('❌ Gagal mengubah status Smart Router', 'error');
    }
}

async function optimizeSmartRouting() {
    const btn = document.getElementById('btn-optimize-router');
    if (btn) btn.disabled = true;
    showToast('🔄 Menjalankan kalkulasi optimasi harga termurah & failover...');

    const res = await fetchAPI('router/optimize', { method: 'POST' });
    if (btn) btn.disabled = false;

    if (res && res.success) {
        showToast(res.msg || `✅ Optimasi selesai: ${res.optimized_clusters} cluster termurah diaktifkan!`);
        await loadSmartRouter();
        await loadProducts();
        await loadOverview();
    } else {
        showToast(`❌ Optimasi gagal: ${res?.error || 'Unknown error'}`, 'error');
    }
}

// ─────────────────────────────────────────────────────────────────────────────
// 11. NOTIFICATION CENTER & EXECUTIVE BRIEFING MODAL (MOBILE RESPONSIVE)
// ─────────────────────────────────────────────────────────────────────────────

let latestAlertsCount = 0;

async function updateNotificationBadge() {
    try {
        const res = await fetchAPI('reports/executive-briefing');
        if (!res || !res.success) return;

        latestAlertsCount = res.alerts_count || 0;
        const badge = document.getElementById('header-notif-badge');

        if (badge) {
            if (latestAlertsCount > 0) {
                badge.style.display = 'flex';
                badge.textContent = latestAlertsCount > 9 ? '9+' : latestAlertsCount;
                badge.title = `${latestAlertsCount} Notifikasi Baru`;
            } else {
                badge.style.display = 'none';
            }
        }
    } catch (e) {
        console.warn('Error updating notif badge:', e);
    }
}

async function openExecutiveBriefingModal() {
    openModal('modal-executive-briefing');

    // Fetch live briefing data
    const res = await fetchAPI('reports/executive-briefing');
    if (!res || !res.success) {
        console.warn('Gagal memuat notifikasi & executive briefing:', res);
        return;
    }

    latestAlertsCount = res.alerts_count || 0;

    // 1. Render Notifications & Real-Time Alerts Feed
    const feedContainer = document.getElementById('briefing-alerts-feed');
    const countBadge = document.getElementById('briefing-notif-count-badge');
    const notifs = res.notifications || [];

    if (countBadge) {
        if (latestAlertsCount === 0) {
            countBadge.textContent = 'Semua Terbaca';
            countBadge.className = 'badge badge-success';
        } else {
            countBadge.textContent = `${latestAlertsCount} Baru`;
            countBadge.className = 'badge badge-danger';
        }
    }

    if (feedContainer) {
        if (notifs.length === 0) {
            feedContainer.innerHTML = `
                <div style="background: rgba(16, 185, 129, 0.06); border: 1px solid rgba(16, 185, 129, 0.2); border-radius: 8px; padding: 12px; text-align: center; color: #34d399; font-size: 12px;">
                    ✅ <b>Semua Normal:</b> Belum ada pesanan gagal bayar atau anomali toko yang memerlukan tindakan.
                </div>
            `;
        } else {
            feedContainer.innerHTML = notifs.map(item => {
                const isUnread = item.is_unread !== false;
                const readStyle = isUnread ? '' : 'opacity: 0.72; filter: saturate(0.85);';
                const unreadDot = isUnread ? '<span style="display:inline-block; width:6px; height:6px; border-radius:50%; background:#f43f5e; margin-right:4px;"></span>' : '';
                return `
                <div class="alert-feed-item type-${item.type || 'info'}" style="${readStyle}">
                    <div class="alert-feed-left">
                        <span class="alert-feed-icon">${item.icon || '🔔'}</span>
                        <div class="alert-feed-content">
                            <div class="alert-feed-header-line">
                                <span class="alert-feed-title">${unreadDot}${escapeHtml(item.title)}</span>
                                <div class="alert-feed-meta-row" style="display: flex; align-items: center; gap: 6px; width: 100%; margin-top: 2px;">
                                    <span class="badge ${item.badge_class || 'badge-info'}" style="font-size: 10px; font-weight: 700;">${escapeHtml(item.badge)}</span>
                                    <span class="alert-feed-time" style="font-size: 10.5px; color: #94a3b8; margin-left: auto; font-weight: 500;">${escapeHtml(item.time || '')}</span>
                                </div>
                            </div>
                            <div class="alert-feed-desc">${escapeHtml(item.desc)}</div>
                        </div>
                    </div>
                    <button type="button" class="alert-feed-action-btn" onclick="closeExecutiveBriefing(false); setActiveSection('${item.action_section || 'overview'}');">
                        ${escapeHtml(item.action_label || 'Buka')} →
                    </button>
                </div>
            `;
            }).join('');
        }
    }

    // Populate Periods & Headers
    const elPeriod = document.getElementById('briefing-period-text');
    if (elPeriod && res.period) elPeriod.textContent = `Periode: ${res.period}`;

    // Revenue & Profit
    const rev = res.revenue || {};
    const elRev = document.getElementById('briefing-revenue');
    const elRevUsd = document.getElementById('briefing-revenue-usd');
    const elProfit = document.getElementById('briefing-profit');
    const elProfitUsd = document.getElementById('briefing-profit-usd');
    const elDelivered = document.getElementById('briefing-delivered-orders');

    if (elRev) elRev.textContent = rev.idr_formatted || `Rp ${(rev.idr || 0).toLocaleString('id-ID')}`;
    if (elRevUsd) elRevUsd.innerHTML = `$${(rev.usd || 0).toFixed(2)} USD • <span class="${(rev.growth_pct || 0) >= 0 ? 'trend-up' : 'trend-down'}" id="briefing-rev-growth">${(rev.growth_pct || 0) >= 0 ? '+' : ''}${rev.growth_pct || 0}%</span> vs mgg lalu`;
    if (elProfit) elProfit.textContent = rev.profit_idr_formatted || `Rp ${(rev.profit_idr || 0).toLocaleString('id-ID')}`;
    if (elProfitUsd) elProfitUsd.textContent = `$${(rev.profit_usd || 0).toFixed(2)} USD`;
    if (elDelivered) elDelivered.textContent = (rev.delivered_orders || 0).toString();

    // Buyer Interactions
    const ia = res.interactions || {};
    const elIaVal = document.getElementById('briefing-interactions');
    const elIaGrowth = document.getElementById('briefing-interactions-growth');
    const elVisitors = document.getElementById('briefing-visitors');

    if (elIaVal) elIaVal.textContent = (ia.total_events || 0).toLocaleString();
    if (elIaGrowth) {
        elIaGrowth.className = (ia.growth_pct || 0) >= 0 ? 'trend-up' : 'trend-down';
        elIaGrowth.textContent = `${(ia.growth_pct || 0) >= 0 ? '+' : ''}${ia.growth_pct || 0}%`;
    }
    if (elVisitors) elVisitors.textContent = (ia.unique_visitors || 0).toLocaleString();

    // Top Browsed / Scrolled Products
    const scrolledContainer = document.getElementById('briefing-scrolled-products');
    if (scrolledContainer) {
        const topProds = res.top_products || [];
        if (topProds.length === 0) {
            scrolledContainer.innerHTML = '<div style="color: var(--text-muted); font-size: 12px; grid-column: 1/-1; text-align: center; padding: 12px;">Belum ada interaksi produk minggu ini.</div>';
        } else {
            scrolledContainer.innerHTML = topProds.slice(0, 6).map((p, idx) => `
                <div class="briefing-product-card">
                    <div class="prod-badge-rank">#${idx + 1} Terpopuler</div>
                    <div class="prod-name-title">${p.emoji || '📦'} ${escapeHtml(p.name)}</div>
                    <div class="prod-metrics-bar">
                        <span class="metric-chip">👁️ <b>${p.views || 0}</b> dilihat</span>
                        <span class="metric-chip">🛒 <b>${p.checkouts || 0}</b> order</span>
                    </div>
                </div>
            `).join('');
        }
    }

    // Multi-Supplier Balances & Status
    const sups = res.suppliers || {};
    const dcBal = sups.digitalcore?.balance || 0;
    const primeBal = sups.prime_digital?.balance || 0;
    const blazeBal = sups.blaze_ott?.balance || 0;
    const nexvoraBal = sups.nexvora?.balance || 0;
    const nanolaromaBal = sups.nanolaroma?.balance || 0;

    const elDcBal = document.getElementById('chip-dc-bal');
    const elPrimeBal = document.getElementById('chip-prime-bal');
    const elBlazeBal = document.getElementById('chip-blaze-bal');
    const elNexvoraBal = document.getElementById('chip-nexvora-bal');
    const elNanolaromaBal = document.getElementById('chip-nanolaroma-bal');

    if (elDcBal) elDcBal.textContent = `$${dcBal.toFixed(2)}`;
    if (elPrimeBal) elPrimeBal.textContent = `$${primeBal.toFixed(2)}`;
    if (elBlazeBal) elBlazeBal.textContent = `$${blazeBal.toFixed(2)}`;
    if (elNexvoraBal) elNexvoraBal.textContent = `$${nexvoraBal.toFixed(2)}`;
    if (elNanolaromaBal) elNanolaromaBal.textContent = `$${nanolaromaBal.toFixed(2)}`;

    // Router & Failover notes
    const elRouterStatus = document.getElementById('briefing-router-status');
    const elNotes = document.getElementById('briefing-failover-notes');

    const routerInfo = res.smart_router || {};
    if (elRouterStatus) {
        elRouterStatus.textContent = `Smart Routing: ${routerInfo.overlapping_products || 0} Klaster Terintegrasi`;
    }

    if (elNotes) {
        const recents = routerInfo.recent_failovers || [];
        const firstNote = recents.length > 0 ? (recents[0].note || recents[0].reason || '') : '';
        if (firstNote) {
            elNotes.innerHTML = `⚠️ <b>Info Failover:</b> ${escapeHtml(firstNote)}`;
        } else {
            elNotes.innerHTML = `✅ <b>Semua Supplier Siaga:</b> Otomatis memilih HPP termurah dan tidak ada kendala stok.`;
        }
    }
}

async function closeExecutiveBriefing(markRead = false) {
    closeModal('modal-executive-briefing');
    if (markRead) {
        try {
            await fetchAPI('notifications/mark-read', { method: 'POST' });
        } catch (e) {
            console.warn('Could not persist mark-read:', e);
        }
        latestAlertsCount = 0;
        sessionStorage.setItem('notif_read_count', '0');
        const badge = document.getElementById('header-notif-badge');
        if (badge) badge.style.display = 'none';
        const countBadge = document.getElementById('briefing-notif-count-badge');
        if (countBadge) {
            countBadge.textContent = 'Semua Terbaca';
            countBadge.className = 'badge badge-success';
        }
        showToast('✅ Semua notifikasi telah ditandai dibaca.');
    }
}

// Initial badge check quietly without auto-opening popup
setTimeout(updateNotificationBadge, 1000);
// Real-time periodic polling for live notifications & auto-refresh
setInterval(updateNotificationBadge, 10000);

// Real-time periodic polling for live notifications & auto-refresh

setInterval(updateNotificationBadge, 10000);


function copyDanaWebhook() {
    const input = document.getElementById('dana-webhook-url');
    if (input) {
        navigator.clipboard.writeText(input.value.trim());
        showToast('📋 URL Webhook DANA berhasil disalin!');
    }
}

async function testDanaWebhook() {
    const sec = document.getElementById('set-dana-secret')?.value?.trim() || 'heyalk_dana_sec_2026';
    const url = `/api/webhook/dana-notif?token=${encodeURIComponent(sec)}`;
    showToast('Menguji webhook DANA...', 'info');
    try {
        const res = await fetch(url, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                title: 'DANA Bisnis',
                text: 'Pembayaran diterima sebesar Rp 15.000 dari TEST',
                amount: 15000
            })
        });
        const data = await res.json();
        if (data && (data.status === 'online' || data.success || data.message)) {
            showToast('✅ Webhook aktif & merespons dengan normal!', 'success');
        } else {
            showToast('⚠️ Webhook merespons: ' + (data.error || data.message || 'OK'), 'warning');
        }
    } catch (e) {
        showToast('❌ Gagal menguji webhook: ' + e.message, 'error');
    }
}


// 10. NEXVORA DIGITAL SHOP INTEGRATION HANDLERS
// ─────────────────────────────────────────────────────────────────────────────

async function syncNexvora() {
    showToast('⚡ Menjalankan sinkronisasi katalog Nexvora Digital Shop...');
    const res = await fetchAPI('sync/nexvora', { method: 'POST' });
    if (res && res.success) {
        showToast(`✅ Nexvora: ${res.synced_products} produk disinkronkan ($${(res.balance || 0).toFixed(2)})`);
        await loadOverview();
        await loadProducts();
        await loadSuppliers();
    } else {
        showToast(`❌ Nexvora sync error: ${res?.error || 'Gagal sinkron'}`, 'error');
    }
}

async function saveNexvoraKey() {
    const input = document.getElementById('input-api-key-nexvora');
    const key = (input ? input.value : '').trim();
    if (!key) {
        showToast('⚠️ Masukkan API Key Nexvora Digital Shop (sk_shop_...)', 'error');
        return;
    }
    const btn = document.getElementById('btn-save-key-nexvora');
    if (btn) btn.disabled = true;

    const res = await fetchAPI('settings/nexvora_key', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ api_key: key })
    });

    if (btn) btn.disabled = false;
    if (res && res.success) {
        showToast(res.msg || '✅ API Key Nexvora Shop berhasil disimpan!');
        await loadOverview();
        await loadProducts();
        await loadSuppliers();
    } else {
        showToast(`❌ Gagal: ${res?.error || 'Unknown error'}`, 'error');
    }
}

// 11. NANOLAROMA STORE INTEGRATION HANDLERS
// ─────────────────────────────────────────────────────────────────────────────

async function syncNanolaroma() {
    showToast('🌸 Menjalankan sinkronisasi katalog Nanolaroma Store...');
    const res = await fetchAPI('sync/nanolaroma', { method: 'POST' });
    if (res && res.success) {
        if (res.is_valid === false && res.error_msg) {
            showToast(`⚠️ Nanolaroma: ${res.error_msg}`, 'warning');
        } else {
            showToast(`✅ Nanolaroma: ${res.synced_products} produk disinkronkan ($${(res.balance || 0).toFixed(2)})`);
        }
        await loadOverview();
        await loadProducts();
        await loadSuppliers();
    } else {
        showToast(`❌ Nanolaroma sync error: ${res?.error || 'Gagal sinkron'}`, 'error');
    }
}

async function autoTranslateAndReorganizeCatalog() {
    showToast('✨ Menerjemahkan nama produk & merapikan urutan Hal 3+ (Hal 1-2 tetap terkunci)...');
    const tr = await fetchAPI('products/auto-translate-names', { method: 'POST' });
    const org = await fetchAPI('catalog/reorganize', { method: 'POST' });
    if (org && org.success) {
        const up = tr?.updated || 0;
        showToast(`✅ Selesai! ${up} nama dirapikan, ${org.total_active} produk aktif tertata (Hal 1-2 tetap aman).`);
        await loadProducts();
        if (typeof loadCatalogLayout === 'function') await loadCatalogLayout();
    } else {
        showToast('❌ Gagal merapikan katalog', 'error');
    }
}

async function saveNanolaromaKey() {
    const input = document.getElementById('input-api-key-nanolaroma');
    const key = (input ? input.value : '').trim();
    if (!key) {
        showToast('⚠️ Masukkan API Key Nanolaroma Store (pk_...)', 'error');
        return;
    }
    const btn = document.getElementById('btn-save-key-nanolaroma');
    if (btn) btn.disabled = true;

    const res = await fetchAPI('settings/nanolaroma_key', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ api_key: key })
    });

    if (btn) btn.disabled = false;
    if (res && res.success) {
        showToast(res.msg || '✅ API Key Nanolaroma Store berhasil disimpan!', res.valid ? 'success' : 'warning');
        await loadOverview();
        await loadProducts();
        await loadSuppliers();
    } else {
        showToast(`❌ Gagal: ${res?.error || 'Unknown error'}`, 'error');
    }
}


// ── 2b. Interactive Catalog Layout Canvas Organizer ────────────────
let canvasLayoutState = {
    preset: 'stock_popular',
    customPins: [],
    inStockFirst: true
};
let canvasDisplayMode = localStorage.getItem('dropship_canvas_display_mode') || 'page';
let canvasReorderMode = localStorage.getItem('dropship_canvas_reorder_mode') || 'insert';
let canvasSwapSourceId = null;
let currentCanvasPage = parseInt(localStorage.getItem('dropship_canvas_active_page') || '1', 10);
let canvasActiveCategoryFilter = 'all';
let canvasDraggedId = null;
let canvasDraggedSlot = null;

// Panning state for agent board
let isPanning = false;
let startX = 0;
let scrollLeftStart = 0;

// Mobile Touch Drag State
let touchDraggedId = null;
let touchDraggedSlot = null;
let touchGhostEl = null;

async function loadCanvasLayoutSettings() {
    try {
        const res = await fetchAPI('catalog/layout');
        if (res && res.success) {
            canvasLayoutState.preset = res.preset || 'stock_popular';
            canvasLayoutState.customPins = Array.isArray(res.custom_pins) ? res.custom_pins : [];
            canvasLayoutState.inStockFirst = res.in_stock_first !== false;
            syncCanvasControlsUI();
            if (currentProductViewMode === 'canvas') {
                renderProductsCanvas();
            }
        }
    } catch (e) {
        console.warn('Could not load canvas layout settings:', e);
    }
}

function syncCanvasControlsUI() {
    const sel = document.getElementById('canvas-preset-select');
    const chk = document.getElementById('canvas-stock-first-toggle');
    if (sel && canvasLayoutState.preset) sel.value = canvasLayoutState.preset;
    if (chk) chk.checked = canvasLayoutState.inStockFirst;

    const btnPage = document.getElementById('btn-mode-page');
    const btnBoard = document.getElementById('btn-mode-board');
    const btnGrid = document.getElementById('btn-mode-grid');
    if (btnPage) btnPage.classList.toggle('active', canvasDisplayMode === 'page');
    if (btnBoard) btnBoard.classList.toggle('active', canvasDisplayMode === 'board');
    if (btnGrid) btnGrid.classList.toggle('active', canvasDisplayMode === 'grid');

    const btnInsert = document.getElementById('btn-reorder-insert');
    const btnSwap = document.getElementById('btn-reorder-swap');
    if (btnInsert) btnInsert.classList.toggle('active', canvasReorderMode !== 'swap');
    if (btnSwap) btnSwap.classList.toggle('active', canvasReorderMode === 'swap');
}

function setCanvasReorderMode(mode) {
    canvasReorderMode = mode === 'swap' ? 'swap' : 'insert';
    localStorage.setItem('dropship_canvas_reorder_mode', canvasReorderMode);
    canvasSwapSourceId = null;
    syncCanvasControlsUI();
    renderProductsCanvas();
    showToast(
        canvasReorderMode === 'swap'
            ? '🔄 Mode Tukar Posisi (Swap) aktif: drag kartu ke target ATAU klik 🔄 Tukar pada 2 kartu!'
            : '📥 Mode Sisipkan (Turun) aktif: drag kartu ke slot tujuan (produk sebelumnya bergeser turun).'
    );
}

function canvasClickSwap(e, prodId, slotIdx) {
    if (e) e.stopPropagation();
    prodId = Number(prodId);
    if (canvasSwapSourceId === prodId) {
        canvasSwapSourceId = null;
        renderProductsCanvas();
        return;
    }
    if (!canvasSwapSourceId) {
        canvasSwapSourceId = prodId;
        renderProductsCanvas();
        showToast(`🔄 Slot #${slotIdx} dipilih! Sekarang klik [🎯 Tukar Ini] pada produk tujuan (bisa lintas halaman).`);
        return;
    }
    const sorted = getSortedCanvasProducts();
    const fromIdx = sorted.findIndex(p => p.id === canvasSwapSourceId);
    const toIdx = sorted.findIndex(p => p.id === prodId);
    canvasSwapSourceId = null;
    if (fromIdx !== -1 && toIdx !== -1 && fromIdx !== toIdx) {
        const orderedIds = sorted.map(p => p.id);
        [orderedIds[fromIdx], orderedIds[toIdx]] = [orderedIds[toIdx], orderedIds[fromIdx]];
        canvasLayoutState.customPins = orderedIds;
        canvasLayoutState.preset = 'custom';
        renderProductsCanvas();
        const elA = document.getElementById(`canvas-card-${orderedIds[toIdx]}`);
        const elB = document.getElementById(`canvas-card-${orderedIds[fromIdx]}`);
        if (elA) elA.classList.add('just-dropped');
        if (elB) elB.classList.add('just-dropped');
        showToast(`🔄 Posisi Slot #${fromIdx + 1} ⇄ Slot #${toIdx + 1} ditukar (produk lain tetap)! Klik "Simpan Tata Letak".`);
    } else {
        renderProductsCanvas();
    }
}

function setCanvasDisplayMode(mode) {
    canvasDisplayMode = mode;
    localStorage.setItem('dropship_canvas_display_mode', mode);
    syncCanvasControlsUI();
    renderProductsCanvas();
}

function canvasSetPage(pageNum) {
    const sorted = getSortedCanvasProducts();
    const totalPages = Math.max(1, Math.ceil(sorted.length / 10));
    currentCanvasPage = Math.max(1, Math.min(parseInt(pageNum, 10) || 1, totalPages));
    localStorage.setItem('dropship_canvas_active_page', currentCanvasPage);
    renderProductsCanvas();

    // Scroll smoothly inside stage to active page column without jumping window
    const stage = document.getElementById('canvas-scroll-stage');
    const targetCol = document.getElementById(`canvas-page-col-${currentCanvasPage}`);
    if (stage && targetCol) {
        stage.scrollTo({
            left: targetCol.offsetLeft - stage.offsetLeft - 8,
            behavior: 'smooth'
        });
    }
}

function canvasChangePage(delta) {
    const sorted = getSortedCanvasProducts();
    const totalPages = Math.max(1, Math.ceil(sorted.length / 10));
    let next = currentCanvasPage + delta;
    if (next >= 1 && next <= totalPages) {
        canvasSetPage(next);
    }
}

function productMatchesCategory(p, cat) {
    if (!cat || cat === 'all') return true;
    const n = (p.name || '').toLowerCase();
    const c = (p.category || '').toLowerCase();

    if (cat === 'ai') {
        return (c.includes('ai') || n.includes('chatgpt') || n.includes('claude') || n.includes('gemini') || n.includes('lovable') || n.includes('deepseek') || n.includes('kimi'))
            && !n.includes('api') && !n.includes('token') && !c.includes('api');
    }
    if (cat === 'streaming') {
        return c.includes('streaming') || n.includes('spotify') || n.includes('netflix') || n.includes('youtube') || n.includes('shahid') || n.includes('prime video') || n.includes('amazon prime');
    }
    if (cat === 'api') {
        return c.includes('api') || c.includes('token') || n.includes('api') || n.includes('token') || n.includes('elevenlabs');
    }
    if (cat === 'productivity') {
        return c.includes('productivity') || n.includes('notion');
    }
    if (cat === 'education') {
        return c.includes('education') || n.includes('duolingo');
    }
    if (cat === 'design') {
        return c.includes('design') || n.includes('canva') || n.includes('adobe') || n.includes('capcut') || n.includes('autodesk');
    }
    if (cat === 'vpn') {
        return c.includes('vpn');
    }
    return true;
}

function filterCanvasCategory(cat) {
    canvasActiveCategoryFilter = cat;
    document.querySelectorAll('.canvas-cat-pill').forEach(btn => {
        btn.classList.toggle('active', btn.getAttribute('data-cat') === cat);
    });

    const batchStrip = document.getElementById('canvas-batch-move-strip');
    const batchTitle = document.getElementById('canvas-batch-title');
    if (batchStrip) {
        if (cat !== 'all') {
            batchStrip.style.display = 'flex';
            const catNames = {
                ai: 'Akun AI',
                streaming: 'Akun Streaming',
                api: 'API & Token',
                productivity: 'Produktivitas',
                education: 'Edukasi',
                design: 'Desain',
                vpn: 'VPN'
            };
            if (batchTitle) batchTitle.textContent = `⚡ Pindahkan Semua ${catNames[cat] || 'Kategori'} ke:`;
        } else {
            batchStrip.style.display = 'none';
        }
    }

    renderProductsCanvas();
}

function updateCategoryCounts(prods) {
    if (!prods || !prods.length) return;
    const counts = { all: prods.length, ai: 0, streaming: 0, api: 0, productivity: 0, education: 0, design: 0, vpn: 0 };
    prods.forEach(p => {
        if (productMatchesCategory(p, 'ai')) counts.ai++;
        if (productMatchesCategory(p, 'streaming')) counts.streaming++;
        if (productMatchesCategory(p, 'api')) counts.api++;
        if (productMatchesCategory(p, 'productivity')) counts.productivity++;
        if (productMatchesCategory(p, 'education')) counts.education++;
        if (productMatchesCategory(p, 'design')) counts.design++;
        if (productMatchesCategory(p, 'vpn')) counts.vpn++;
    });

    for (const [key, val] of Object.entries(counts)) {
        const el = document.getElementById(`count-cat-${key}`);
        if (el) el.textContent = val;
    }
}

let canvasShowDisabled = false;

function toggleCanvasShowDisabled(checked) {
    canvasShowDisabled = Boolean(checked);
    currentCanvasPage = 1;
    renderProductsCanvas();
}

function getSortedCanvasProducts() {
    if (!currentProducts || !currentProducts.length) return [];
    const prods = [...currentProducts].filter(p => canvasShowDisabled || Boolean(p.enabled));
    const pins = canvasLayoutState.customPins || [];
    const pinMap = new Map();
    pins.forEach((id, idx) => pinMap.set(Number(id), idx));

    const preset = canvasLayoutState.preset || 'stock_popular';
    const inStockFirst = canvasLayoutState.inStockFirst;

    if (preset === 'page_segregated') {
        const pinned = prods.filter(p => pinMap.has(p.id));
        pinned.sort((a, b) => pinMap.get(a.id) - pinMap.get(b.id));

        const unpinned = prods.filter(p => !pinMap.has(p.id));

        const isAiStream = (p) => {
            const n = (p.name || '').toLowerCase();
            const c = (p.category || '').toLowerCase();
            if (c.includes('api') || c.includes('token') || n.includes('api') || n.includes('token') || n.includes('elevenlabs')) return false;
            return c.includes('ai tools') || c.includes('streaming') || n.includes('spotify') || n.includes('gemini') || n.includes('lovable') || n.includes('canva') || n.includes('netflix') || n.includes('youtube');
        };

        const isApiToken = (p) => {
            const n = (p.name || '').toLowerCase();
            const c = (p.category || '').toLowerCase();
            return c.includes('api') || c.includes('token') || n.includes('api') || n.includes('token') || n.includes('elevenlabs');
        };

        const rankAiStream = (p) => {
            const n = (p.name || '').toLowerCase();
            const hasStock = p.stock > 0 ? 0 : 1;
            const sr = inStockFirst ? hasStock : 0;
            let br = 20;
            if (n.includes('gemini pro') && !n.includes('18')) br = 1;
            else if (n.includes('spotify 3 month') || (n.includes('spotify') && (n.includes('link') || n.includes('redeem')))) br = 2;
            else if (n.includes('lovable')) br = 3;
            else if (n.includes('canva pro')) br = 4;
            else if (n.includes('claude pro')) br = 5;
            else if (n.includes('netflix')) br = 6;
            else if (n.includes('youtube')) br = 7;
            else if (n.includes('spotify')) br = 8;
            else if (n.includes('gemini')) br = 9;
            return sr * 1000 + br;
        };

        const rankApiToken = (p) => {
            const n = (p.name || '').toLowerCase();
            const hasStock = p.stock > 0 ? 0 : 1;
            const sr = inStockFirst ? hasStock : 0;
            let br = 15;
            if (n.includes('100$ api claude') || (n.includes('claude') && n.includes('api') && !n.includes('test'))) br = 1;
            else if (n.includes('elevenlabs')) br = 2;
            else if (n.includes('deepseek') || n.includes('kimi')) br = 3;
            else if (n.includes('500$')) br = 4;
            else if (n.includes('10m') && !n.includes('test')) br = 5;
            else if (n.includes('50m')) br = 6;
            else if (n.includes('100m')) br = 7;
            else if (n.includes('test')) br = 50;
            return sr * 1000 + br;
        };

        const rankOthers = (p) => {
            const n = (p.name || '').toLowerCase();
            const hasStock = p.stock > 0 ? 0 : 1;
            const sr = inStockFirst ? hasStock : 0;
            let br = 25;
            if (n.includes('notion')) br = 1;
            else if (n.includes('duolingo')) br = 2;
            else if (n.includes('adobe')) br = 3;
            else if (n.includes('capcut')) br = 4;
            return sr * 1000 + br;
        };

        const aiStreamProds = unpinned.filter(isAiStream).sort((a, b) => rankAiStream(a) - rankAiStream(b) || a.our_price - b.our_price);
        const apiTokenProds = unpinned.filter(isApiToken).sort((a, b) => rankApiToken(a) - rankApiToken(b) || a.our_price - b.our_price);
        const otherProds = unpinned.filter(p => !isAiStream(p) && !isApiToken(p)).sort((a, b) => rankOthers(a) - rankOthers(b) || a.our_price - b.our_price);

        const page1Count = Math.max(0, 10 - pinned.filter(p => pinMap.get(p.id) < 10).length);
        const page2Count = Math.max(0, 10 - pinned.filter(p => pinMap.get(p.id) >= 10 && pinMap.get(p.id) < 20).length);

        const page1Unpinned = aiStreamProds.slice(0, page1Count);
        const page2Unpinned = apiTokenProds.slice(0, page2Count);
        const restUnpinned = [...aiStreamProds.slice(page1Count), ...apiTokenProds.slice(page2Count), ...otherProds];

        const orderedUnpinned = [...page1Unpinned, ...page2Unpinned, ...restUnpinned];

        const res = [];
        let unpinnedIdx = 0;
        const totalLen = prods.length;
        for (let i = 0; i < totalLen; i++) {
            const pinMatch = pinned.find(p => pinMap.get(p.id) === i);
            if (pinMatch) {
                res.push(pinMatch);
            } else if (unpinnedIdx < orderedUnpinned.length) {
                res.push(orderedUnpinned[unpinnedIdx++]);
            }
        }
        for (const p of pinned) {
            if (!res.includes(p)) res.push(p);
        }
        return res;
    }

    return prods.sort((a, b) => {
        const isPinnedA = pinMap.has(a.id);
        const isPinnedB = pinMap.has(b.id);

        // 1. PINNED PRODUCTS STRICTLY PRESERVE THEIR PINNED POSITION (EVEN IF STOCK IS 0!)
        if (isPinnedA && isPinnedB) {
            return pinMap.get(a.id) - pinMap.get(b.id);
        }
        if (isPinnedA) return -1;
        if (isPinnedB) return 1;

        // 2. UNPINNED PRODUCTS: Live stock prioritization
        const hasStockA = a.stock > 0 ? 0 : 1;
        const hasStockB = b.stock > 0 ? 0 : 1;
        const stockDiff = inStockFirst ? (hasStockA - hasStockB) : 0;
        if (stockDiff !== 0) return stockDiff;

        // Preset brand rank
        const getRank = (p) => {
            const n = (p.name || '').toLowerCase();
            const c = (p.category || '').toLowerCase();
            if (preset === 'ai_hero') {
                if (n.includes('chatgpt') || n.includes('chat gpt')) return 1;
                if (n.includes('100$ api claude') || n.includes('claude pro')) return 2;
                if (n.includes('gemini pro') && !n.includes('18')) return 3;
                if (n.includes('canva pro')) return 4;
                if (n.includes('lovable')) return 5;
                if (n.includes('elevenlabs')) return 6;
                if (n.includes('deepseek') || n.includes('kimi')) return 7;
                if (n.includes('spotify')) return 8;
                if (n.includes('youtube') || n.includes('netflix')) return 9;
                if (n.includes('notion')) return 10;
                if (n.includes('duolingo')) return 11;
                if (c === 'ai tools') return 17;
                if (c === 'streaming') return 20;
                return 50;
            } else if (preset === 'streaming') {
                if (n.includes('spotify')) return 1;
                if (n.includes('netflix')) return 2;
                if (n.includes('youtube')) return 3;
                if (c === 'streaming') return 4;
                if (n.includes('gemini pro')) return 8;
                return 30;
            } else {
                // Default stock_popular (Gemini, Spotify, Lovable, Claude, Notion, Duolingo, ElevenLabs, DeepSeek)
                if (n.includes('gemini pro') && !n.includes('18')) return 1;
                if (n.includes('spotify 3 month') || (n.includes('spotify') && (n.includes('link') || n.includes('redeem')))) return 2;
                if (n.includes('lovable')) return 3;
                if (n.includes('100$ api claude') || n.includes('claude pro')) return 4;
                if (n.includes('notion plus') || (n.includes('notion') && n.includes('12m'))) return 5;
                if (n.includes('duolingo super') || (n.includes('duolingo') && n.includes('12m'))) return 6;
                if (n.includes('elevenlabs')) return 7;
                if (n.includes('deepseek') || n.includes('kimi')) return 8;
                if (n.includes('spotify')) return 9;
                if (n.includes('gemini')) return 10;
                if (n.includes('chatgpt') || n.includes('chat gpt')) return 11;
                if (n.includes('canva')) return 12;
                if (n.includes('youtube')) return 13;
                if (n.includes('netflix')) return 14;
                if (c === 'ai tools') return 20;
                if (c === 'streaming') return 25;
                if (c === 'design' || n.includes('adobe')) return 30;
                if (c === 'productivity') return 35;
                if (c === 'education') return 40;
                if (c.includes('vpn')) return 45;
                return 60;
            }
        };

        const rankA = getRank(a);
        const rankB = getRank(b);
        if (rankA !== rankB) return rankA - rankB;
        return a.our_price - b.our_price;
    });
}

function renderProductsCanvas() {
    const stage = document.getElementById('canvas-scroll-stage');
    if (!stage) return;

    const prevScrollLeft = stage.scrollLeft;
    const prevScrollY = window.scrollY;

    syncCanvasControlsUI();
    const sorted = getSortedCanvasProducts();
    if (!sorted || sorted.length === 0) {
        stage.innerHTML = '<div style="text-align: center; padding: 30px; color: var(--text-muted);">Belum ada produk yang tersinkronkan.</div>';
        return;
    }

    updateCategoryCounts(sorted);

    const totalProducts = sorted.length;
    const totalPages = Math.max(1, Math.ceil(totalProducts / 10));
    if (currentCanvasPage > totalPages) {
        currentCanvasPage = totalPages;
        localStorage.setItem('dropship_canvas_active_page', currentCanvasPage);
    }

    // Populate Page Navigation Bar & Drop Target Tabs
    renderCanvasPageNav(sorted, totalPages);

    // Setup stage class
    stage.className = `canvas-scroll-stage mode-${canvasDisplayMode}`;

    if (canvasDisplayMode === 'page') {
        renderCanvasModePage(sorted, totalPages, stage);
    } else if (canvasDisplayMode === 'board') {
        renderCanvasModeBoard(sorted, totalPages, stage);
    } else {
        renderCanvasModeGrid(sorted, totalPages, stage);
    }

    // Always preserve stage scroll and window position across renders
    if (stage) stage.scrollLeft = prevScrollLeft;
    window.scrollTo(0, prevScrollY);
}

function renderCanvasPageNav(sorted, totalPages) {
    const pillsWrap = document.getElementById('canvas-page-pills');
    const badgeEl = document.getElementById('canvas-page-summary-badge');
    const prevBtn = document.querySelector('.canvas-page-arrow-btn[onclick*="-1"]');
    const nextBtn = document.querySelector('.canvas-page-arrow-btn[onclick*="1"]');

    if (prevBtn) prevBtn.disabled = currentCanvasPage <= 1;
    if (nextBtn) nextBtn.disabled = currentCanvasPage >= totalPages;

    if (pillsWrap) {
        let pillsHtml = '';
        for (let p = 1; p <= totalPages; p++) {
            const pageSlice = sorted.slice((p - 1) * 10, p * 10);
            const readyCount = pageSlice.filter(x => x.stock > 0).length;
            const isActive = p === currentCanvasPage;
            pillsHtml += `
                <button type="button" 
                        class="canvas-page-tab ${isActive ? 'active' : ''}" 
                        id="canvas-page-tab-${p}"
                        data-page="${p}"
                        onclick="canvasSetPage(${p})"
                        ondragover="canvasOnPageTabDragOver(event, ${p})"
                        ondragleave="canvasOnPageTabDragLeave(event)"
                        ondrop="canvasOnPageTabDrop(event, ${p})"
                        title="Klik untuk buka Hal ${p} • Atau drag & drop kartu produk ke sini untuk memindahkannya">
                    📄 Hal ${p}
                    <span class="tab-badge-ready">${readyCount} Ready</span>
                </button>
            `;
        }
        pillsWrap.innerHTML = pillsHtml;

        // Auto scroll active tab into view
        const activeTab = document.getElementById(`canvas-page-tab-${currentCanvasPage}`);
        if (activeTab && pillsWrap.scroll) {
            pillsWrap.scrollTo({
                left: activeTab.offsetLeft - pillsWrap.offsetLeft - 40,
                behavior: 'smooth'
            });
        }
    }

    if (badgeEl) {
        const startSlot = (currentCanvasPage - 1) * 10 + 1;
        const endSlot = Math.min(currentCanvasPage * 10, sorted.length);
        badgeEl.textContent = `Hal ${currentCanvasPage} / ${totalPages} (Slot #${startSlot} - #${endSlot}) • ${sorted.length} Total Katalog`;
    }
}

function renderCard(p, slotIdx, totalPages) {
    const isPinned = (canvasLayoutState.customPins || []).includes(p.id);
    const supplierBadge = p.supplier_id === 'prime_digital'
        ? '<span class="badge" style="background: rgba(168,85,247,0.18); color: #c084fc; border: 1px solid rgba(168,85,247,0.35); font-weight: 700;">💎 Prime</span>'
        : p.supplier_id === 'digitalcore'
        ? '<span class="badge" style="background: rgba(59,130,246,0.18); color: #60a5fa; border: 1px solid rgba(59,130,246,0.35); font-weight: 700;">⚡ DC</span>'
        : p.supplier_id === 'blaze_ott'
        ? '<span class="badge" style="background: rgba(249,115,22,0.18); color: #fb923c; border: 1px solid rgba(249,115,22,0.35); font-weight: 700;">🔥 Blaze</span>'
        : p.supplier_id === 'nexvora'
        ? '<span class="badge" style="background: rgba(16,185,129,0.18); color: #34d399; border: 1px solid rgba(16,185,129,0.35); font-weight: 700;">🌐 Nexvora</span>'
        : p.supplier_id === 'nanolaroma'
        ? '<span class="badge" style="background: rgba(236,72,153,0.18); color: #f472b6; border: 1px solid rgba(236,72,153,0.35); font-weight: 700;">🌸 Nanolaroma</span>'
        : `<span class="badge" style="background: var(--bg-hover); color: var(--text-secondary);">${escapeHtml(p.supplier_id || '')}</span>`;

    let stockBadge = '';
    if (!p.enabled) {
        const why = p.auto_disabled_reason === 'smart_router' ? 'Standby Duplikat' : 'Nonaktif';
        stockBadge = `<span class="badge" style="background: rgba(148, 163, 184, 0.18); color: #94a3b8; font-size: 9.5px; padding: 2px 6px; border-radius: 4px; font-weight: 700;">⏸️ ${why} (${p.stock})</span>`;
    } else if (isPinned && p.stock <= 0) {
        stockBadge = `<span class="badge badge-pinned-locked" style="font-size: 9.5px; padding: 2px 6px;" title="Produk dipin: Posisi slot terkunci permanen!">📌 🔴 0 Habis</span>`;
    } else if (p.stock > 0) {
        stockBadge = `<span class="badge" style="background: rgba(16, 185, 129, 0.18); color: #34d399; font-size: 9.5px; padding: 2px 6px; border-radius: 4px; font-weight: 700;">🟢 ${p.stock} Ready</span>`;
    } else {
        stockBadge = `<span class="badge" style="background: rgba(244, 63, 94, 0.18); color: #fb7185; font-size: 9.5px; padding: 2px 6px; border-radius: 4px; font-weight: 700;">🔴 0 Habis</span>`;
    }

    const rate = p.usd_rate || currentUsdRate || 16300;
    const priceIdr = p.price_idr || (Math.ceil(p.our_price * rate / 1000.0) * 1000);
    const costIdr = p.cost_idr || (Math.ceil(p.supplier_price * rate / 1000.0) * 1000);

    const slotTag = slotIdx <= 10
        ? `<span class="canvas-slot-tag top-slot">Slot #${slotIdx}</span>`
        : `<span class="canvas-slot-tag">Slot #${slotIdx}</span>`;

    const pinBtn = isPinned
        ? `<button type="button" class="canvas-btn-mini pin-active" onclick="canvasUnpinItem(${p.id})" title="Lepas Pin">❌</button>`
        : `<button type="button" class="canvas-btn-mini" onclick="canvasPinItem(${p.id})" title="Kunci Posisi (Pin)">📌</button>`;

    const matchesFilter = productMatchesCategory(p, canvasActiveCategoryFilter);
    const cardClasses = [
        'canvas-card',
        isPinned ? 'is-pinned' : '',
        !matchesFilter ? 'is-dimmed' : '',
        (canvasActiveCategoryFilter !== 'all' && matchesFilter) ? 'is-highlighted' : ''
    ].filter(Boolean).join(' ');

    const currentCardPage = Math.ceil(slotIdx / 10);
    const isSwapSource = canvasSwapSourceId === p.id;
    const swapCardStyle = isSwapSource ? 'border: 2px solid #f59e0b; box-shadow: 0 0 0 2px rgba(245,158,11,0.28);' : '';
    const swapBtnLabel = isSwapSource ? '✖️ Batal' : (canvasSwapSourceId ? '🎯 Tukar Ini' : '🔄 Tukar');
    const swapBtnStyle = isSwapSource
        ? 'background: rgba(245,158,11,0.25); color: #fbbf24; border-color: #f59e0b;'
        : (canvasSwapSourceId ? 'background: rgba(16,185,129,0.22); color: #34d399; border-color: #10b981;' : '');

    return `
    <div class="${cardClasses}" 
         id="canvas-card-${p.id}"
         data-prod-id="${p.id}"
         data-slot-idx="${slotIdx}"
         style="${swapCardStyle}"
         draggable="true"
         ondragstart="canvasOnCardDragStart(event, ${p.id}, ${slotIdx})"
         ondragover="canvasOnCardDragOver(event, ${p.id}, ${slotIdx})"
         ondragleave="canvasOnCardDragLeave(event)"
         ondrop="canvasOnCardDrop(event, ${p.id}, ${slotIdx})"
         ondragend="canvasOnCardDragEnd(event)">
        
        <!-- Top Row: Drag Handle, Slot Tag, Stock Badge -->
        <div class="canvas-card-top-row">
            <div style="display: flex; align-items: center; gap: 6px;">
                <span class="canvas-card-handle" 
                      ontouchstart="canvasOnTouchStart(event, ${p.id}, ${slotIdx})"
                      title="Geser posisi kartu ini">⠿</span>
                ${slotTag}
            </div>
            ${stockBadge}
        </div>

        <!-- Prominent Product Title Row (Always 100% Visible & Bold) -->
        <div class="canvas-card-title-row">
            <span class="canvas-card-emoji">${p.emoji || '📦'}</span>
            <div class="canvas-card-name" title="${escapeHtml(p.name)}">
                ${escapeHtml(p.name)}
            </div>
        </div>

        <!-- Meta Row: Duration, Supplier, Category -->
        <div class="canvas-card-meta-row">
            ${p.duration ? `<span class="canvas-meta-item">⏰ ${escapeHtml(p.duration)}</span>` : ''}
            ${supplierBadge}
            <span class="canvas-meta-category">${escapeHtml(p.category || 'General')}</span>
        </div>

        <!-- Bottom Row: Price & Mini Action Buttons -->
        <div class="canvas-card-bot-row">
            <div class="canvas-price-box">
                <span class="canvas-price-val">Rp ${priceIdr.toLocaleString('id-ID')}</span>
                <span class="canvas-price-sub">Modal: Rp ${costIdr.toLocaleString('id-ID')}</span>
            </div>
            <div class="canvas-btn-group">
                <div style="position: relative; display: inline-block;">
                    <button type="button" class="canvas-btn-mini" onclick="toggleCardPagePicker(event, ${p.id})" title="Pindahkan ke halaman lain...">
                        📄 Hal ▾
                    </button>
                    <div class="canvas-page-picker-dropdown" id="page-picker-${p.id}" style="display: none;">
                        <div class="swap-dropdown-title" style="font-size: 9px; padding: 2px 4px;">Pindah ke:</div>
                        <div style="display: grid; grid-template-columns: repeat(3, 1fr); gap: 3px;">
                            ${Array.from({length: totalPages}, (_, i) => i + 1).map(pageNum => `
                                <button type="button" 
                                        class="canvas-page-picker-item ${currentCardPage === pageNum ? 'active' : ''}" 
                                        onclick="canvasMoveToPage(${p.id}, ${pageNum})">
                                    Hal ${pageNum}
                                </button>
                            `).join('')}
                        </div>
                    </div>
                </div>
                <button type="button" class="canvas-btn-mini" style="${swapBtnStyle}" onclick="canvasClickSwap(event, ${p.id}, ${slotIdx})" title="Tukar Posisi 1-Lawan-1 tanpa menggeser produk lain">${swapBtnLabel}</button>
                <button type="button" class="canvas-btn-mini" onclick="canvasMoveItem(${p.id}, -1)" title="Geser Naik 1 Slot">⬆️</button>
                <button type="button" class="canvas-btn-mini" onclick="canvasMoveItem(${p.id}, 1)" title="Geser Turun 1 Slot">⬇️</button>
                ${pinBtn}
            </div>
        </div>
    </div>
    `;
}
function toggleCardPagePicker(e, prodId) {
    e.stopPropagation();
    const dropdown = document.getElementById(`page-picker-${prodId}`);
    if (!dropdown) return;
    const isShown = dropdown.style.display === 'grid';
    document.querySelectorAll('.canvas-page-picker-dropdown').forEach(d => d.style.display = 'none');
    document.querySelectorAll('.canvas-page-swap-dropdown').forEach(d => d.style.display = 'none');
    dropdown.style.display = isShown ? 'none' : 'grid';
}

document.addEventListener('click', () => {
    document.querySelectorAll('.canvas-page-picker-dropdown').forEach(d => d.style.display = 'none');
    document.querySelectorAll('.canvas-page-swap-dropdown').forEach(d => d.style.display = 'none');
});

// --- RENDER MODES ---

// ── DUAL-PAGE SIDE-BY-SIDE FLOW & ENTIRE PAGE DRAG SWAP ───────────────
let pageDraggedNum = null;

function renderCanvasModePage(sorted, totalPages, stage) {
    let stageHtml = '';
    const prevScrollLeft = stage ? stage.scrollLeft : 0;
    
    // Render all pages side-by-side in a horizontal row (2 pages fit on screen at once)
    for (let p = 1; p <= totalPages; p++) {
        const start = (p - 1) * 10;
        const pageProds = sorted.slice(start, start + 10);
        const readyCount = pageProds.filter(x => x.stock > 0).length;
        const startSlot = start + 1;
        const endSlot = Math.min(start + pageProds.length, sorted.length);
        const badgeClass = p === 1 ? 'badge-page1' : (p === 2 ? 'badge-page2' : 'badge-page-other');
        const colColorClass = p === 1 ? 'page-col-p1' : (p === 2 ? 'page-col-p2' : '');

        stageHtml += `
        <div class="canvas-page-column ${colColorClass}" 
             id="canvas-page-col-${p}"
             data-page-num="${p}"
             ondragover="canvasOnPageDragOver(event, ${p})"
             ondragleave="canvasOnPageDragLeave(event)"
             ondrop="canvasOnPageDrop(event, ${p})">
            
            <!-- Page Column Header with Drag Handle & Swap Controls -->
            <div class="canvas-page-col-header"
                 draggable="true"
                 ondragstart="canvasOnPageDragStart(event, ${p})"
                 ondragend="canvasOnPageDragEnd(event)"
                 title="Tahan dan geser header ini untuk menukar seluruh 10 produk di Halaman ${p} dengan halaman lain!">
                <div style="display: flex; align-items: center; gap: 7px;">
                    <span class="canvas-page-drag-pill" title="Drag seluruh halaman">⠿ Hal ${p}</span>
                    <span class="canvas-page-title-text"><b>HALAMAN ${p} BOT</b></span>
                    <span class="canvas-zone-badge ${badgeClass}">Slot #${startSlot} - #${endSlot}</span>
                </div>
                
                <div class="canvas-page-header-actions">
                    <span class="badge" style="background: rgba(16, 185, 129, 0.15); color: #34d399; font-weight: 700; font-size: 9.5px; padding: 2px 5px;">
                        🟢 ${readyCount} Ready
                    </span>
                    
                    <!-- 1-Click Page Swap Buttons -->
                    <div class="canvas-page-swap-group">
                        ${p > 1 ? `<button type="button" class="btn-swap-page-arrow" onclick="canvasSwapPages(${p}, ${p-1})" title="Tukar posisi seluruh 10 produk Hal ${p} dengan Hal ${p-1}">◀</button>` : ''}
                        
                        <div style="position: relative; display: inline-block;">
                            <button type="button" class="btn-swap-page-select" onclick="togglePageSwapDropdown(event, ${p})" title="Tukar posisi 10 produk dengan halaman lain...">
                                🔄 Tukar ▾
                            </button>
                            <div class="canvas-page-swap-dropdown" id="page-swap-picker-${p}" style="display: none;">
                                <div class="swap-dropdown-title">Tukar 10 produk Hal ${p} dengan:</div>
                                <div class="swap-dropdown-grid">
                                    ${Array.from({length: totalPages}, (_, i) => i + 1).filter(n => n !== p).map(targetNum => `
                                        <button type="button" class="swap-dropdown-item" onclick="canvasSwapPages(${p}, ${targetNum})">
                                            Hal ${targetNum}
                                        </button>
                                    `).join('')}
                                </div>
                            </div>
                        </div>
                        
                        ${p < totalPages ? `<button type="button" class="btn-swap-page-arrow" onclick="canvasSwapPages(${p}, ${p+1})" title="Tukar posisi seluruh 10 produk Hal ${p} dengan Hal ${p+1}">▶</button>` : ''}
                    </div>
                </div>
            </div>

            <!-- 10-Slot Single Stack (1 Layout Kolom Penuh, BUKAN 2 Grid Kolom) -->
            <div class="canvas-page-10stack" id="canvas-stack-page-${p}">
                ${pageProds.map((prod, idx) => renderCard(prod, start + idx + 1, totalPages)).join('')}
            </div>
        </div>
        `;
    }

    stage.innerHTML = stageHtml;

    // Restore exact scroll position without jumps or shifts
    if (stage) {
        stage.scrollLeft = prevScrollLeft;
    }

    attachBoardPanListeners(stage);
}

function togglePageSwapDropdown(e, p) {
    e.stopPropagation();
    const dropdown = document.getElementById(`page-swap-picker-${p}`);
    if (!dropdown) return;
    const isShown = dropdown.style.display === 'block';
    document.querySelectorAll('.canvas-page-swap-dropdown').forEach(d => d.style.display = 'none');
    document.querySelectorAll('.canvas-page-picker-dropdown').forEach(d => d.style.display = 'none');
    document.querySelectorAll('.canvas-page-swap-dropdown').forEach(d => d.style.display = 'none');
    dropdown.style.display = isShown ? 'none' : 'block';
}

function canvasSwapPages(pageA, pageB) {
    pageA = parseInt(pageA, 10);
    pageB = parseInt(pageB, 10);
    if (pageA === pageB || isNaN(pageA) || isNaN(pageB)) return;

    const sorted = getSortedCanvasProducts();
    const totalPages = Math.max(1, Math.ceil(sorted.length / 10));
    if (pageA < 1 || pageA > totalPages || pageB < 1 || pageB > totalPages) return;

    const startA = (pageA - 1) * 10;
    const endA = Math.min(startA + 10, sorted.length);
    const startB = (pageB - 1) * 10;
    const endB = Math.min(startB + 10, sorted.length);

    const prodsA = sorted.slice(startA, endA);
    const prodsB = sorted.slice(startB, endB);

    const orderedIds = sorted.map(p => p.id);

    if (prodsA.length === prodsB.length) {
        for (let i = 0; i < prodsA.length; i++) {
            orderedIds[startA + i] = prodsB[i].id;
            orderedIds[startB + i] = prodsA[i].id;
        }
    } else {
        const idsA = prodsA.map(p => p.id);
        const idsB = prodsB.map(p => p.id);
        if (startA < startB) {
            orderedIds.splice(startB, idsB.length, ...idsA);
            orderedIds.splice(startA, idsA.length, ...idsB);
        } else {
            orderedIds.splice(startA, idsA.length, ...idsB);
            orderedIds.splice(startB, idsB.length, ...idsA);
        }
    }

    canvasLayoutState.customPins = orderedIds;
    canvasLayoutState.preset = 'custom';

    // Preserve scroll position exactly (no jump or shift)
    const stage = document.getElementById('canvas-scroll-stage');
    const prevScrollLeft = stage ? stage.scrollLeft : 0;
    const prevScrollY = window.scrollY;

    renderProductsCanvas();

    if (stage) stage.scrollLeft = prevScrollLeft;
    window.scrollTo(0, prevScrollY);

    // Trigger visual pop animation on both swapped page columns
    setTimeout(() => {
        const colA = document.getElementById(`canvas-page-col-${pageA}`);
        const colB = document.getElementById(`canvas-page-col-${pageB}`);
        if (colA) colA.classList.add('page-just-swapped');
        if (colB) colB.classList.add('page-just-swapped');
    }, 40);

    showToast(`🧲 Berhasil menukar seluruh produk Halaman ${pageA} (10 item) ⇄ Halaman ${pageB} (10 item)! Klik 'Simpan Tata Letak' untuk menerapkan.`);
}

function canvasOnPageDragStart(e, pageNum) {
    pageDraggedNum = pageNum;
    e.dataTransfer.effectAllowed = 'move';
    try {
        e.dataTransfer.setData('text/plain', 'page:' + pageNum);
    } catch(err){}
    const col = document.getElementById(`canvas-page-col-${pageNum}`);
    if (col) col.classList.add('is-page-dragging');
}

function canvasOnPageDragOver(e, targetPage) {
    if (!pageDraggedNum || pageDraggedNum === targetPage) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = 'move';
    const col = document.getElementById(`canvas-page-col-${targetPage}`);
    if (col) col.classList.add('page-swap-dock-target');
}

function canvasOnPageDragLeave(e) {
    const col = e.currentTarget;
    if (col) col.classList.remove('page-swap-dock-target');
}

function canvasOnPageDrop(e, targetPage) {
    e.preventDefault();
    e.stopPropagation();
    document.querySelectorAll('.canvas-page-column').forEach(c => c.classList.remove('page-swap-dock-target', 'is-page-dragging'));

    if (!pageDraggedNum || pageDraggedNum === targetPage) {
        canvasOnPageDragEnd(e);
        return;
    }

    canvasSwapPages(pageDraggedNum, targetPage);
    canvasOnPageDragEnd(e);
}

function canvasOnPageDragEnd(e) {
    pageDraggedNum = null;
    document.querySelectorAll('.canvas-page-column').forEach(c => c.classList.remove('page-swap-dock-target', 'is-page-dragging'));
}


function renderCanvasModeBoard(sorted, totalPages, stage) {
    let stageHtml = '';
    for (let p = 1; p <= totalPages; p++) {
        const start = (p - 1) * 10;
        const pageProds = sorted.slice(start, start + 10);
        const badgeClass = p === 1 ? 'badge-page1' : (p === 2 ? 'badge-page2' : 'badge-page-other');
        const titleText = p === 1 ? 'HALAMAN 1 BOT' : (p === 2 ? 'HALAMAN 2 BOT' : `HALAMAN ${p} KATALOG`);

        stageHtml += `
        <div class="canvas-zone canvas-zone-col" 
             id="canvas-zone-${p}"
             ondragover="canvasOnZoneDragOver(event)"
             ondragleave="canvasOnZoneDragLeave(event)"
             ondrop="canvasOnZoneDrop(event, ${p})">
            <div class="canvas-zone-header">
                <div class="canvas-zone-title">
                    <span>📋 <b>${titleText}</b></span>
                </div>
                <span class="canvas-zone-badge ${badgeClass}">Slot #${start + 1} — #${start + pageProds.length}</span>
            </div>
            <div class="canvas-grid" id="canvas-grid-page-${p}">
                ${pageProds.map((prod, idx) => renderCard(prod, start + idx + 1, totalPages)).join('')}
            </div>
        </div>
        `;
    }
    stage.innerHTML = stageHtml;
    attachBoardPanListeners(stage);
}

function renderCanvasModeGrid(sorted, totalPages, stage) {
    stage.innerHTML = `
    <div class="canvas-grid canvas-grid-unified" style="display: grid; grid-template-columns: repeat(auto-fill, minmax(280px, 1fr)); gap: 14px;">
        ${sorted.map((p, idx) => renderCard(p, idx + 1, totalPages)).join('')}
    </div>
    `;
}

function attachBoardPanListeners(stage) {
    if (canvasDisplayMode !== 'board') return;

    stage.onmousedown = (e) => {
        if (e.target.closest('.canvas-card') || e.target.closest('button') || e.target.closest('input') || e.target.closest('select')) {
            return;
        }
        isPanning = true;
        startX = e.pageX - stage.offsetLeft;
        scrollLeftStart = stage.scrollLeft;
    };

    window.onmouseup = () => {
        isPanning = false;
    };

    stage.onmousemove = (e) => {
        if (!isPanning) return;
        e.preventDefault();
        const x = e.pageX - stage.offsetLeft;
        const walk = (x - startX) * 1.5;
        stage.scrollLeft = scrollLeftStart - walk;
    };
}

// ── FLUID MAGNETIC DRAG & DROP LOGIC ─────────────────────────────────

function clearMagneticShifts() {
    document.querySelectorAll('.canvas-card').forEach(c => {
        c.classList.remove('shift-down', 'shift-up', 'shift-left', 'shift-right', 'magnetic-dock-target');
    });
}

function canvasOnCardDragStart(e, prodId, slotIdx) {
    canvasDraggedId = prodId;
    canvasDraggedSlot = slotIdx;
    e.dataTransfer.effectAllowed = 'move';
    try {
        e.dataTransfer.setData('text/plain', String(prodId));
    } catch(err){}
    const card = document.getElementById(`canvas-card-${prodId}`);
    if (card) card.classList.add('is-dragging');
}

function canvasOnCardDragOver(e, targetProdId, targetSlot) {
    e.preventDefault();
    e.dataTransfer.dropEffect = 'move';

    if (!canvasDraggedId || canvasDraggedId === targetProdId) return;

    // Apply fluid magnetic shift:
    // If targetSlot < canvasDraggedSlot, cards from targetSlot to (canvasDraggedSlot-1) shift down/right
    // If targetSlot > canvasDraggedSlot, cards from (canvasDraggedSlot+1) to targetSlot shift up/left
    document.querySelectorAll('.canvas-card').forEach(card => {
        const slot = parseInt(card.getAttribute('data-slot-idx'), 10);
        const id = parseInt(card.getAttribute('data-prod-id'), 10);
        
        card.classList.remove('shift-down', 'shift-up', 'magnetic-dock-target');

        if (id === targetProdId) {
            card.classList.add('magnetic-dock-target');
        } else if (canvasReorderMode !== 'swap') {
            if (targetSlot < canvasDraggedSlot && slot >= targetSlot && slot < canvasDraggedSlot) {
                card.classList.add('shift-down');
            } else if (targetSlot > canvasDraggedSlot && slot <= targetSlot && slot > canvasDraggedSlot) {
                card.classList.add('shift-up');
            }
        }
    });
}

function canvasOnCardDragLeave(e) {
    // Handled dynamically on next dragOver
}

function canvasOnCardDrop(e, targetProdId, targetSlot) {
    e.preventDefault();
    e.stopPropagation();
    clearMagneticShifts();

    if (!canvasDraggedId || canvasDraggedId === targetProdId) {
        canvasOnCardDragEnd(e);
        return;
    }

    const sorted = getSortedCanvasProducts();
    const fromIdx = sorted.findIndex(p => p.id === canvasDraggedId);
    const toIdx = sorted.findIndex(p => p.id === targetProdId);

    if (fromIdx !== -1 && toIdx !== -1) {
        const orderedIds = sorted.map(p => p.id);
        if (canvasReorderMode === 'swap') {
            [orderedIds[fromIdx], orderedIds[toIdx]] = [orderedIds[toIdx], orderedIds[fromIdx]];
        } else {
            const [moved] = orderedIds.splice(fromIdx, 1);
            orderedIds.splice(toIdx, 0, moved);
        }

        canvasLayoutState.customPins = orderedIds;
        canvasLayoutState.preset = 'custom';
        renderProductsCanvas();

        const droppedEl = document.getElementById(`canvas-card-${canvasDraggedId}`);
        if (droppedEl) droppedEl.classList.add('just-dropped');

        showToast(
            canvasReorderMode === 'swap'
                ? `🔄 Posisi Slot #${fromIdx + 1} ⇄ Slot #${toIdx + 1} berhasil ditukar (produk lain tetap)! Klik "Simpan Tata Letak".`
                : `📥 Produk disisipkan ke Slot #${toIdx + 1} (produk sebelumnya turun)! Klik "Simpan Tata Letak".`
        );
    }
    canvasOnCardDragEnd(e);
}

function canvasOnCardDragEnd(e) {
    canvasDraggedId = null;
    canvasDraggedSlot = null;
    clearMagneticShifts();
    document.querySelectorAll('.canvas-card').forEach(c => c.classList.remove('is-dragging'));
    document.querySelectorAll('.canvas-page-tab').forEach(t => t.classList.remove('is-tab-drag-hover'));
    document.querySelectorAll('.canvas-zone').forEach(z => z.classList.remove('is-drag-hover'));
}

// ── Drop Targets on Page Tabs (Antar-Halaman Interaktif) ──────────────

function canvasOnPageTabDragOver(e, targetPage) {
    e.preventDefault();
    e.dataTransfer.dropEffect = 'move';
    const tab = document.getElementById(`canvas-page-tab-${targetPage}`);
    if (tab) tab.classList.add('is-tab-drag-hover');
}

function canvasOnPageTabDragLeave(e) {
    const tab = e.currentTarget;
    if (tab) tab.classList.remove('is-tab-drag-hover');
}

function canvasOnPageTabDrop(e, targetPage) {
    e.preventDefault();
    e.stopPropagation();
    document.querySelectorAll('.canvas-page-tab').forEach(t => t.classList.remove('is-tab-drag-hover'));

    if (!canvasDraggedId) return;
    canvasMoveToPage(canvasDraggedId, targetPage);
}

function canvasOnZoneDragOver(e) {
    e.preventDefault();
    e.dataTransfer.dropEffect = 'move';
    const zone = e.currentTarget;
    if (zone) zone.classList.add('is-drag-hover');
}

function canvasOnZoneDragLeave(e) {
    const zone = e.currentTarget;
    if (zone) zone.classList.remove('is-drag-hover');
}

function canvasOnZoneDrop(e, zonePage) {
    e.preventDefault();
    document.querySelectorAll('.canvas-zone').forEach(z => z.classList.remove('is-drag-hover'));
    if (!canvasDraggedId) return;
    canvasMoveToPage(canvasDraggedId, zonePage);
}

// ── Pindah Halaman & Mutasi Urutan ───────────────────────────────────

function canvasMoveToPage(prodId, targetPage) {
    prodId = Number(prodId);
    targetPage = Math.max(1, parseInt(targetPage, 10));
    const sorted = getSortedCanvasProducts();
    const currIdx = sorted.findIndex(p => p.id === prodId);
    if (currIdx === -1) return;

    // Calculate target slot (index 0 of the target page)
    let targetIdx = (targetPage - 1) * 10;
    targetIdx = Math.min(Math.max(0, targetIdx), sorted.length - 1);

    const orderedIds = sorted.map(p => p.id);
    const [moved] = orderedIds.splice(currIdx, 1);
    orderedIds.splice(targetIdx, 0, moved);

    canvasLayoutState.customPins = orderedIds;
    canvasLayoutState.preset = 'custom';

    // Switch view to target page
    currentCanvasPage = targetPage;
    localStorage.setItem('dropship_canvas_active_page', currentCanvasPage);
    renderProductsCanvas();

    const cardEl = document.getElementById(`canvas-card-${prodId}`);
    if (cardEl) cardEl.classList.add('just-dropped');

    showToast(`🚀 Produk berhasil dipindahkan ke Halaman ${targetPage}! Urutan produk lainnya bergeser menyesuaikan.`);
}

function canvasMoveItem(prodId, delta) {
    prodId = Number(prodId);
    const sorted = getSortedCanvasProducts();
    const currIdx = sorted.findIndex(p => p.id === prodId);
    if (currIdx === -1) return;

    const targetIdx = currIdx + delta;
    if (targetIdx < 0 || targetIdx >= sorted.length) return;

    const orderedIds = sorted.map(p => p.id);
    const [moved] = orderedIds.splice(currIdx, 1);
    orderedIds.splice(targetIdx, 0, moved);

    canvasLayoutState.customPins = orderedIds;
    canvasLayoutState.preset = 'custom';
    renderProductsCanvas();
}

function canvasPinItem(prodId) {
    prodId = Number(prodId);
    let pins = canvasLayoutState.customPins || [];
    pins = pins.filter(id => Number(id) !== prodId);
    pins.unshift(prodId);
    canvasLayoutState.customPins = pins;
    canvasLayoutState.preset = 'custom';
    renderProductsCanvas();
    showToast(`📌 Produk #${prodId} dikunci di urutan teratas! (Posisi tetap terkunci meskipun stok 0).`);
}

function canvasUnpinItem(prodId) {
    prodId = Number(prodId);
    let pins = canvasLayoutState.customPins || [];
    canvasLayoutState.customPins = pins.filter(id => Number(id) !== prodId);
    renderProductsCanvas();
    showToast(`Unpin produk #${prodId}.`);
}

function batchMoveActiveCategory(targetPage) {
    if (!canvasActiveCategoryFilter || canvasActiveCategoryFilter === 'all') {
        showToast('Pilih salah satu kategori filter terlebih dahulu.', 'warning');
        return;
    }

    const sorted = getSortedCanvasProducts();
    const matchingIds = sorted.filter(p => productMatchesCategory(p, canvasActiveCategoryFilter)).map(p => p.id);
    if (!matchingIds.length) {
        showToast('Tidak ada produk pada kategori ini.', 'warning');
        return;
    }

    let targetIdx = (targetPage - 1) * 10;
    let orderedIds = sorted.map(p => p.id);
    orderedIds = orderedIds.filter(id => !matchingIds.includes(id));
    targetIdx = Math.min(targetIdx, orderedIds.length);
    orderedIds.splice(targetIdx, 0, ...matchingIds);

    canvasLayoutState.customPins = orderedIds;
    canvasLayoutState.preset = 'custom';
    currentCanvasPage = targetPage;
    localStorage.setItem('dropship_canvas_active_page', currentCanvasPage);
    renderProductsCanvas();

    showToast(`⚡ ${matchingIds.length} produk kategori "${canvasActiveCategoryFilter.toUpperCase()}" berhasil dipindahkan ke Halaman ${targetPage}! Klik 'Simpan Tata Letak' untuk menerapkan.`);
}

function onCanvasPresetChange(val) {
    canvasLayoutState.preset = val;
    renderProductsCanvas();
    showToast(`🎯 Preset susunan diubah ke "${val}". Klik 'Simpan Tata Letak ke Bot' untuk menerapkan.`);
}

function toggleCanvasStockFirst(checked) {
    canvasLayoutState.inStockFirst = checked;
    renderProductsCanvas();
}

// ── MOBILE TOUCH DRAG & DROP SUPPORT ─────────────────────────────────

function canvasOnTouchStart(e, prodId, slotIdx) {
    if (e.touches.length !== 1) return;
    touchDraggedId = prodId;
    touchDraggedSlot = slotIdx;

    const origCard = document.getElementById(`canvas-card-${prodId}`);
    if (!origCard) return;

    origCard.classList.add('is-dragging');

    // Create ghost element
    if (touchGhostEl) touchGhostEl.remove();
    touchGhostEl = origCard.cloneNode(true);
    touchGhostEl.id = 'canvas-touch-ghost';
    touchGhostEl.className = 'drag-touch-ghost';
    const touch = e.touches[0];
    touchGhostEl.style.left = `${touch.clientX}px`;
    touchGhostEl.style.top = `${touch.clientY}px`;
    document.body.appendChild(touchGhostEl);

    document.addEventListener('touchmove', canvasOnTouchMove, { passive: false });
    document.addEventListener('touchend', canvasOnTouchEnd, { passive: false });
}

function canvasOnTouchMove(e) {
    if (!touchGhostEl || !touchDraggedId) return;
    e.preventDefault();
    const touch = e.touches[0];
    touchGhostEl.style.left = `${touch.clientX}px`;
    touchGhostEl.style.top = `${touch.clientY}px`;

    // Detect target element under finger
    touchGhostEl.style.visibility = 'hidden';
    const elemBelow = document.elementFromPoint(touch.clientX, touch.clientY);
    touchGhostEl.style.visibility = 'visible';

    if (!elemBelow) return;

    // Check if hovering over page tab
    const tabEl = elemBelow.closest('.canvas-page-tab');
    document.querySelectorAll('.canvas-page-tab').forEach(t => t.classList.remove('is-tab-drag-hover'));
    if (tabEl) {
        tabEl.classList.add('is-tab-drag-hover');
        clearMagneticShifts();
        return;
    }

    // Check if hovering over card
    const cardEl = elemBelow.closest('.canvas-card');
    if (cardEl) {
        const targetId = parseInt(cardEl.getAttribute('data-prod-id'), 10);
        const targetSlot = parseInt(cardEl.getAttribute('data-slot-idx'), 10);
        if (targetId && targetId !== touchDraggedId) {
            document.querySelectorAll('.canvas-card').forEach(card => {
                const slot = parseInt(card.getAttribute('data-slot-idx'), 10);
                const id = parseInt(card.getAttribute('data-prod-id'), 10);
                card.classList.remove('shift-down', 'shift-up', 'magnetic-dock-target');

                if (id === targetId) {
                    card.classList.add('magnetic-dock-target');
                } else if (targetSlot < touchDraggedSlot && slot >= targetSlot && slot < touchDraggedSlot) {
                    card.classList.add('shift-down');
                } else if (targetSlot > touchDraggedSlot && slot <= targetSlot && slot > touchDraggedSlot) {
                    card.classList.add('shift-up');
                }
            });
        }
    }
}

function canvasOnTouchEnd(e) {
    document.removeEventListener('touchmove', canvasOnTouchMove);
    document.removeEventListener('touchend', canvasOnTouchEnd);

    if (!touchGhostEl || !touchDraggedId) {
        cleanupTouchDrag();
        return;
    }

    const touch = e.changedTouches[0];
    touchGhostEl.style.visibility = 'hidden';
    const elemBelow = document.elementFromPoint(touch.clientX, touch.clientY);
    touchGhostEl.style.visibility = 'visible';

    if (elemBelow) {
        // Drop on page tab
        const tabEl = elemBelow.closest('.canvas-page-tab');
        if (tabEl) {
            const targetPage = parseInt(tabEl.getAttribute('data-page'), 10);
            if (targetPage) {
                canvasMoveToPage(touchDraggedId, targetPage);
                cleanupTouchDrag();
                return;
            }
        }

        // Drop on card
        const cardEl = elemBelow.closest('.canvas-card');
        if (cardEl) {
            const targetId = parseInt(cardEl.getAttribute('data-prod-id'), 10);
            const targetSlot = parseInt(cardEl.getAttribute('data-slot-idx'), 10);
            if (targetId && targetId !== touchDraggedId) {
                const sorted = getSortedCanvasProducts();
                const fromIdx = sorted.findIndex(p => p.id === touchDraggedId);
                const toIdx = sorted.findIndex(p => p.id === targetId);
                if (fromIdx !== -1 && toIdx !== -1) {
                    const orderedIds = sorted.map(p => p.id);
                    if (canvasReorderMode === 'swap') {
                        [orderedIds[fromIdx], orderedIds[toIdx]] = [orderedIds[toIdx], orderedIds[fromIdx]];
                    } else {
                        const [moved] = orderedIds.splice(fromIdx, 1);
                        orderedIds.splice(toIdx, 0, moved);
                    }

                    canvasLayoutState.customPins = orderedIds;
                    canvasLayoutState.preset = 'custom';
                    renderProductsCanvas();

                    const droppedEl = document.getElementById(`canvas-card-${touchDraggedId}`);
                    if (droppedEl) droppedEl.classList.add('just-dropped');

                    showToast(
                        canvasReorderMode === 'swap'
                            ? `🔄 Posisi #${fromIdx + 1} ⇄ #${toIdx + 1} ditukar! Klik "Simpan Tata Letak".`
                            : '📥 Produk disisipkan (lainnya turun)! Klik "Simpan Tata Letak" untuk menerapkan.'
                    );
                }
            }
        }
    }

    cleanupTouchDrag();
}

function cleanupTouchDrag() {
    if (touchGhostEl) {
        touchGhostEl.remove();
        touchGhostEl = null;
    }
    touchDraggedId = null;
    touchDraggedSlot = null;
    clearMagneticShifts();
    document.querySelectorAll('.canvas-card').forEach(c => c.classList.remove('is-dragging'));
    document.querySelectorAll('.canvas-page-tab').forEach(t => t.classList.remove('is-tab-drag-hover'));
}

// ── SAVE & RESET CATALOG LAYOUT ──────────────────────────────────────

async function saveCanvasLayout() {
    const btn = document.getElementById('btn-save-canvas-layout');
    if (btn) btn.disabled = true;

    showToast('💾 Menyimpan susunan tata letak katalog...');
    try {
        const res = await fetchAPI('catalog/layout', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                preset: canvasLayoutState.preset,
                custom_pins: canvasLayoutState.customPins,
                in_stock_first: canvasLayoutState.inStockFirst
            })
        });

        if (res && res.success) {
            showToast(res.msg || '✅ Tata letak katalog berhasil disimpan & disinkronkan ke bot!');
            await loadProducts();
        } else {
            showToast(res?.error || 'Gagal menyimpan tata letak', 'error');
        }
    } catch (e) {
        showToast(`Error: ${e}`, 'error');
    } finally {
        if (btn) btn.disabled = false;
    }
}

async function resetCanvasLayout() {
    canvasLayoutState.preset = 'stock_popular';
    canvasLayoutState.customPins = [];
    canvasLayoutState.inStockFirst = true;
    renderProductsCanvas();
    await saveCanvasLayout();
    showToast('🔄 Susunan katalog dikembalikan ke rekomendasi stok terlaris.');
}

// Hook into initDashboard
document.addEventListener('DOMContentLoaded', () => {
    loadCanvasLayoutSettings();
});
