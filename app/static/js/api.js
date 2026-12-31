/**
 * Shared API client, token storage helper, toast notifications, and formatting utilities.
 *
 * Authentication note:
 *   Browser sessions authenticate automatically via the HttpOnly ``access_token`` cookie.
 *   We also mirror the bearer token in sessionStorage so explicit API fetch calls carry
 *   ``Authorization: Bearer <token>`` consistently while clearing automatically when the
 *   browser tab closes.
 */
window.StockSenseAPI = (function () {
    const TOKEN_KEY = 'stocksense_access_token';

    /** Save an access token returned by login or registration. */
    function setToken(token) {
        if (token) {
            window.sessionStorage.setItem(TOKEN_KEY, token);
        }
    }

    /** Retrieve the active bearer token, if stored in this tab. */
    function getToken() {
        return window.sessionStorage.getItem(TOKEN_KEY);
    }

    /** Remove client-side token state during sign-out or 401 expiry. */
    function clearToken() {
        window.sessionStorage.removeItem(TOKEN_KEY);
    }

    /**
     * Execute a JSON HTTP request against the FastAPI backend.
     * Automatically sends cookies, attaches bearer header when available, and surfaces
     * human-readable validation messages from FastAPI ``detail`` payloads.
     */
    async function request(url, options = {}) {
        const headers = {
            'Content-Type': 'application/json',
            ...(options.headers || {}),
        };
        // Prefer an explicit bearer header when available, falling back to HttpOnly cookies
        const token = getToken();
        if (token && !headers.Authorization) {
            headers.Authorization = `Bearer ${token}`;
        }

        // same-origin ensures HttpOnly auth cookies accompany every API request
        const response = await fetch(url, {
            credentials: 'same-origin',
            ...options,
            headers,
        });

        let payload = null;
        // Parse JSON only when the server advertises JSON to handle CSV or empty responses safely
        const contentType = response.headers.get('content-type') || '';
        if (contentType.includes('application/json')) {
            payload = await response.json();
        } else {
            payload = await response.text();
        }

        if (!response.ok) {
            let message = `Request failed (${response.status})`;
            if (payload && typeof payload === 'object' && payload.detail) {
                // Handle both string errors and Pydantic validation error lists
                if (Array.isArray(payload.detail)) {
                    message = payload.detail.map((item) => item.msg || JSON.stringify(item)).join('; ');
                } else {
                    message = String(payload.detail);
                }
            }
            // Attach HTTP status so callers can distinguish 401 expiry from 422 validation errors
            const err = new Error(message);
            err.status = response.status;
            throw err;
        }

        return payload;
    }

    /** Display a transient DaisyUI toast notification in the bottom-right corner. */
    function toast(message, type = 'info') {
        const container = document.getElementById('toast-container');
        if (!container) return;

        const alertClass = {
            success: 'alert-success text-white',
            error: 'alert-error text-white',
            warning: 'alert-warning text-slate-900',
            info: 'alert-info text-white',
        }[type] || 'alert-info text-white';

        const node = document.createElement('div');
        node.className = `alert ${alertClass} shadow-lg text-sm py-2.5 px-4`;
        node.textContent = message;
        container.appendChild(node);

        setTimeout(() => {
            node.remove();
        }, 3800);
    }

    /** Open the shared DaisyUI confirmation modal and resolve to true/false. */
    function confirm(title, message) {
        return new Promise((resolve) => {
            const modal = document.getElementById('confirm-modal');
            const titleEl = document.getElementById('confirm-modal-title');
            const msgEl = document.getElementById('confirm-modal-message');
            const okBtn = document.getElementById('confirm-modal-ok');
            const cancelBtn = document.getElementById('confirm-modal-cancel');

            if (!modal) {
                resolve(window.confirm(message));
                return;
            }

            titleEl.textContent = title || 'Confirm Action';
            msgEl.textContent = message || 'Are you sure you want to continue?';

            const cleanup = (result) => {
                okBtn.onclick = null;
                cancelBtn.onclick = null;
                modal.close();
                resolve(result);
            };

            okBtn.onclick = () => cleanup(true);
            cancelBtn.onclick = () => cleanup(false);
            modal.showModal();
        });
    }

    /** Format numeric or string monetary values as USD currency. */
    function formatCurrency(value) {
        const num = Number(value || 0);
        return `$${num.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
    }

    /** Format ISO-8601 timestamps into a compact, readable local date/time string. */
    function formatDate(isoString) {
        if (!isoString) return '—';
        const d = new Date(isoString);
        if (Number.isNaN(d.getTime())) return String(isoString);
        return d.toLocaleString('en-US', {
            year: 'numeric',
            month: 'short',
            day: '2-digit',
            hour: '2-digit',
            minute: '2-digit',
        });
    }

    /** Map canonical backend stock status codes to DaisyUI badge classes. */
    function statusBadgeClass(status) {
        if (status === 'out_of_stock') return 'badge-error text-white';
        if (status === 'low_stock') return 'badge-warning text-slate-900';
        return 'badge-success text-white';
    }

    /** Convert snake_case stock status codes into human-friendly badge labels. */
    function statusLabel(status) {
        if (status === 'out_of_stock') return 'Out of Stock';
        if (status === 'low_stock') return 'Low Stock';
        return 'In Stock';
    }

    return {
        setToken,
        getToken,
        clearToken,
        request,
        toast,
        confirm,
        formatCurrency,
        formatDate,
        statusBadgeClass,
        statusLabel,
    };
})();
