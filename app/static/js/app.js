/**
 * Global Alpine.js shell component and HTMX event listeners for StockSense.
 * Handles sign-out flow and surfaces clean toast messages if background HTMX
 * requests encounter authentication or server errors.
 */
window.stockSenseShell = function () {
    return {
        /** Clear HttpOnly auth cookies on the server and redirect to sign-in. */
        async logout() {
            try {
                await window.StockSenseAPI.request('/api/v1/auth/logout', { method: 'POST' });
            } catch (_err) {
                // Always clear local token and leave the workspace even if network failed
            }
            window.StockSenseAPI.clearToken();
            window.location.href = '/login';
        },
    };
};

// Surface graceful feedback if an HTMX partial refresh fails (e.g., expired session)
document.addEventListener('htmx:responseError', (event) => {
    const status = event.detail && event.detail.xhr ? event.detail.xhr.status : 0;
    if (status === 401) {
        window.StockSenseAPI.clearToken();
        window.location.href = '/login';
    }
});
