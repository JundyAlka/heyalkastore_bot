/* ══════════════════════════════════════════════════════════════════════════════
   AURORA THEME & CHART.JS SYNCHRONIZATION CONTROLLER
   Manages "Midnight Aurora Glass" (dark) & "Frosted Periwinkle Glass" (light)
   with zero-lag Chart.js palette/grid updates and persistent user preference.
   ══════════════════════════════════════════════════════════════════════════════ */

(function () {
    const STORAGE_KEY = 'heyalk-aurora-theme';

    function getAuroraTheme() {
        const attr = document.documentElement.getAttribute('data-theme');
        if (attr === 'light' || attr === 'dark') return attr;
        try {
            const saved = localStorage.getItem(STORAGE_KEY);
            if (saved === 'light' || saved === 'dark') return saved;
        } catch (_) {}
        return 'dark';
    }

    function getAuroraChartTokens(theme) {
        const isDark = (theme || getAuroraTheme()) === 'dark';
        return {
            isDark,
            text: isDark ? '#8e9cb8' : '#475569',
            title: isDark ? '#f8fafc' : '#0f172a',
            grid: isDark ? 'rgba(255, 255, 255, 0.05)' : 'rgba(15, 23, 42, 0.07)',
            tooltipBg: isDark ? 'rgba(10, 16, 36, 0.95)' : 'rgba(255, 255, 255, 0.97)',
            tooltipBorder: isDark ? 'rgba(74, 118, 255, 0.35)' : 'rgba(37, 76, 230, 0.22)',
            tooltipTitle: isDark ? '#f8fafc' : '#0f172a',
            tooltipBody: isDark ? '#cbd5e1' : '#334155',
            donutBorder: isDark ? '#0a1236' : '#ffffff',
            accent: isDark ? '#2b55ff' : '#254ce6',
            accentSoft: isDark ? 'rgba(43, 85, 255, 0.28)' : 'rgba(37, 76, 230, 0.16)',
            cyan: isDark ? '#22d3ee' : '#0284c7',
            purple: isDark ? '#8faeff' : '#6d28d9',
            green: isDark ? '#10b981' : '#059669',
            emptyDonut: isDark ? '#1e293b' : '#e2e8f0',
        };
    }

    function updateToggleButtons(theme) {
        const isDark = theme === 'dark';
        const buttons = document.querySelectorAll('[data-aurora-theme-toggle]');
        buttons.forEach((btn) => {
            btn.setAttribute('aria-pressed', String(!isDark));
            btn.setAttribute(
                'title',
                isDark
                    ? 'Tema: Midnight Aurora Glass (Klik untuk Light Mode)'
                    : 'Tema: Frosted Periwinkle Glass (Klik untuk Dark Mode)'
            );
            const iconEl = btn.querySelector('.theme-toggle-icon');
            const labelEl = btn.querySelector('.theme-toggle-label');
            if (iconEl) {
                iconEl.innerHTML = isDark
                    ? '<svg class="ui-ic" aria-hidden="true"><use href="#ic-moon"/></svg>'
                    : '<svg class="ui-ic" aria-hidden="true"><use href="#ic-sun"/></svg>';
            }
            if (labelEl) labelEl.textContent = isDark ? 'Midnight' : 'Periwinkle';
        });
    }

    function syncAuroraChartsTheme(theme) {
        if (typeof Chart === 'undefined') return;
        const tokens = getAuroraChartTokens(theme);

        Chart.defaults.color = tokens.text;
        Chart.defaults.borderColor = tokens.grid;
        if (Chart.defaults.plugins && Chart.defaults.plugins.legend && Chart.defaults.plugins.legend.labels) {
            Chart.defaults.plugins.legend.labels.color = tokens.text;
        }

        const instances = Chart.instances ? Object.values(Chart.instances) : [];
        instances.forEach((chart) => {
            if (!chart || !chart.options) return;

            // Update scale grid & tick colors
            if (chart.options.scales) {
                Object.values(chart.options.scales).forEach((scale) => {
                    if (!scale) return;
                    if (scale.grid) scale.grid.color = tokens.grid;
                    if (scale.ticks) scale.ticks.color = tokens.text;
                });
            }

            // Update legend & tooltip colors
            if (chart.options.plugins) {
                if (chart.options.plugins.legend && chart.options.plugins.legend.labels) {
                    chart.options.plugins.legend.labels.color = tokens.text;
                }
                if (chart.options.plugins.tooltip) {
                    chart.options.plugins.tooltip.backgroundColor = tokens.tooltipBg;
                    chart.options.plugins.tooltip.borderColor = tokens.tooltipBorder;
                    chart.options.plugins.tooltip.titleColor = tokens.tooltipTitle;
                    chart.options.plugins.tooltip.bodyColor = tokens.tooltipBody;
                }
            }

            // Update doughnut segment separators & line point borders
            if (chart.data && Array.isArray(chart.data.datasets)) {
                chart.data.datasets.forEach((ds) => {
                    if (chart.config && chart.config.type === 'doughnut') {
                        if (ds.borderWidth && ds.borderWidth > 0) {
                            ds.borderColor = tokens.donutBorder;
                        }
                    } else if (chart.config && chart.config.type === 'line') {
                        if (ds.pointBorderColor) {
                            ds.pointBorderColor = tokens.donutBorder;
                        }
                    }
                });
            }

            try {
                chart.update('none');
            } catch (_) {}
        });
    }

    function setAuroraTheme(theme, persist = true) {
        const normalized = theme === 'light' ? 'light' : 'dark';
        const html = document.documentElement;
        html.setAttribute('data-theme', normalized);
        if (normalized === 'dark') {
            html.classList.add('dark');
        } else {
            html.classList.remove('dark');
        }

        if (persist) {
            try {
                localStorage.setItem(STORAGE_KEY, normalized);
            } catch (_) {}
        }

        updateToggleButtons(normalized);
        syncAuroraChartsTheme(normalized);
        return normalized;
    }

    function toggleAuroraTheme() {
        const next = getAuroraTheme() === 'dark' ? 'light' : 'dark';
        return setAuroraTheme(next, true);
    }

    window.AuroraTheme = {
        getTheme: getAuroraTheme,
        setTheme: setAuroraTheme,
        toggle: toggleAuroraTheme,
        getChartTokens: getAuroraChartTokens,
        syncCharts: syncAuroraChartsTheme,
    };
    window.toggleAuroraTheme = toggleAuroraTheme;

    // Apply immediately on script load and bind UI once DOM is ready
    const initial = getAuroraTheme();
    setAuroraTheme(initial, false);

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', () => {
            updateToggleButtons(getAuroraTheme());
            syncAuroraChartsTheme(getAuroraTheme());
        });
    } else {
        updateToggleButtons(initial);
    }
})();
