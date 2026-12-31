/**
 * Reusable Chart.js factory helpers for StockSense dashboards and forecasting views.
 * Existing chart instances are tracked and destroyed before re-rendering so window
 * filters never trigger overlapping canvas hover artifacts.
 */
window.StockSenseCharts = (function () {
    const registry = {};

    /** Destroy any previous chart bound to the same canvas element ID. */
    function reset(canvasId) {
        if (registry[canvasId]) {
            registry[canvasId].destroy();
            delete registry[canvasId];
        }
    }

    /** Render a smooth sales revenue line chart from TimeSeriesPoint objects. */
    function renderSalesTrend(canvasId, points) {
        const el = document.getElementById(canvasId);
        if (!el || !window.Chart) return;
        // Destroy any existing instance on this canvas before mounting updated data
        reset(canvasId);

        registry[canvasId] = new Chart(el, {
            type: 'line',
            data: {
                labels: points.map((p) => p.label),
                datasets: [{
                    label: 'Revenue ($)',
                    data: points.map((p) => p.value),
                    borderColor: '#2563eb',
                    backgroundColor: 'rgba(37, 99, 235, 0.10)',
                    borderWidth: 2,
                    tension: 0.3,
                    fill: true,
                    // Keep idle markers subtle while enlarging hovered points for inspection
                    pointRadius: 2,
                    pointHoverRadius: 5,
                }],
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: { legend: { display: false } },
                scales: {
                    // Cap X-axis labels so 30-day charts remain legible on mobile screens
                    x: { grid: { display: false }, ticks: { maxTicksLimit: 8, color: '#64748b' } },
                    y: { beginAtZero: true, grid: { color: '#f1f5f9' }, ticks: { color: '#64748b' } },
                },
            },
        });
    }

    /** Render a horizontal bar chart showing stocked units grouped by category. */
    function renderCategoryDistribution(canvasId, points) {
        const el = document.getElementById(canvasId);
        if (!el || !window.Chart) return;
        reset(canvasId);

        registry[canvasId] = new Chart(el, {
            type: 'bar',
            data: {
                labels: points.map((p) => p.label),
                datasets: [{
                    label: 'Units in Stock',
                    data: points.map((p) => p.value),
                    backgroundColor: '#0f766e',
                    borderRadius: 6,
                }],
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: { legend: { display: false } },
                scales: {
                    x: { grid: { display: false }, ticks: { color: '#64748b' } },
                    y: { beginAtZero: true, grid: { color: '#f1f5f9' }, ticks: { color: '#64748b' } },
                },
            },
        });
    }

    /** Render a doughnut chart summarizing in-stock, low-stock, and out-of-stock SKUs. */
    function renderStockHealth(canvasId, slices) {
        const el = document.getElementById(canvasId);
        if (!el || !window.Chart) return;
        reset(canvasId);

        registry[canvasId] = new Chart(el, {
            type: 'doughnut',
            data: {
                labels: slices.map((s) => s.status),
                datasets: [{
                    data: slices.map((s) => s.count),
                    backgroundColor: ['#10b981', '#f59e0b', '#ef4444'],
                    borderWidth: 2,
                    borderColor: '#ffffff',
                }],
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                cutout: '66%',
                plugins: {
                    legend: { position: 'bottom', labels: { usePointStyle: true, boxWidth: 8 } },
                },
            },
        });
    }

    /** Render a paired bar chart comparing current stock against predicted demand. */
    function renderForecastComparison(canvasId, items) {
        const el = document.getElementById(canvasId);
        if (!el || !window.Chart) return;
        reset(canvasId);

        registry[canvasId] = new Chart(el, {
            type: 'bar',
            data: {
                labels: items.map((i) => i.product_sku || i.product_name),
                datasets: [
                    {
                        label: 'Current Stock',
                        data: items.map((i) => i.current_stock_snapshot),
                        backgroundColor: '#3b82f6',
                        borderRadius: 4,
                    },
                    {
                        label: 'Predicted Demand',
                        data: items.map((i) => i.predicted_demand),
                        backgroundColor: '#f59e0b',
                        borderRadius: 4,
                    },
                ],
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                scales: {
                    x: { grid: { display: false } },
                    y: { beginAtZero: true, grid: { color: '#f1f5f9' } },
                },
            },
        });
    }

    return {
        renderSalesTrend,
        renderCategoryDistribution,
        renderStockHealth,
        renderForecastComparison,
    };
})();
