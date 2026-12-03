import api from './api';

const ALLOWED_PATHS_BY_ROLE = {
    guest: new Set(['/', '/register']),
    citizen: new Set([
        '/citizen/dashboard',
        '/citizen/my-complaints',
        '/citizen/progress-dashboard',
        '/citizen/heatmap',
        '/citizen/blockchain-ledger',
        '/citizen/notifications',
        '/citizen/emergency-assistant',
    ]),
    authority: new Set([
        '/admin/dashboard',
        '/admin/all-complaints',
        '/admin/resolve',
        '/admin/analytics',
        '/admin/ngo-requests',
        '/admin/blockchain-ledger',
        '/admin/traffic-prediction',
        '/admin/blocked',
    ]),
    ngo: new Set([
        '/ngo/dashboard',
        '/ngo/available-issues',
        '/ngo/my-requests',
        '/ngo/assigned-issues',
    ]),
};

export function getAuthSnapshot() {
    const token = localStorage.getItem('token');
    let user = null;
    try {
        user = JSON.parse(localStorage.getItem('user') || 'null');
    } catch {
        user = null;
    }

    if (!token || !user || !user.role) {
        return { roleContext: 'guest', identityKey: 'guest' };
    }

    const rawRole = String(user.role).trim().toLowerCase();
    let roleContext = 'guest';
    if (rawRole === 'authority' || rawRole === 'admin') {
        roleContext = 'authority';
    } else if (rawRole === 'ngo') {
        roleContext = 'ngo';
    } else if (rawRole === 'citizen') {
        roleContext = 'citizen';
    }

    const identityKey = `${roleContext}:${user.email || user.id || user.name || 'user'}`;
    return { roleContext, identityKey };
}

export function filterNavigationLinks(links, roleContext) {
    if (!Array.isArray(links)) return [];
    const allowed = ALLOWED_PATHS_BY_ROLE[roleContext] || ALLOWED_PATHS_BY_ROLE.guest;
    return links.filter(
        (item) =>
            item &&
            typeof item.path === 'string' &&
            typeof item.label === 'string' &&
            allowed.has(item.path)
    );
}

function toFriendlyChatError(err) {
    if (typeof navigator !== 'undefined' && navigator.onLine === false) {
        return 'You appear to be offline. Please check your internet connection and try again.';
    }
    if (err?.code === 'ECONNABORTED') {
        return 'The assistant is taking longer than expected to respond. Please try again.';
    }
    if (!err?.response) {
        return 'Unable to connect to the assistant service right now. Please try again.';
    }

    const statusCode = err.response.status;
    const detail = typeof err.response.data?.detail === 'string' ? err.response.data.detail.trim() : '';

    if (statusCode === 400 || statusCode === 422) {
        return detail || 'Please enter a valid message before sending.';
    }
    if (statusCode === 429) {
        return 'The assistant is receiving too many requests right now. Please wait a moment and try again.';
    }
    if (statusCode === 503 || statusCode === 502 || statusCode === 504) {
        return detail || 'The assistant service is temporarily unavailable. Please try again shortly.';
    }
    return 'Something went wrong while getting a response. Please try again.';
}

export async function sendChatbotMessage({
    message,
    history,
    currentPath,
    roleContext,
    contextComplaintIds = [],
}) {
    try {
        const res = await api.post(
            '/chatbot/message',
            {
                message,
                history,
                current_path: currentPath,
                context_complaint_ids: contextComplaintIds,
            },
            { timeout: 28000 }
        );

        const data = res?.data;
        if (!data || typeof data.reply !== 'string' || !data.reply.trim()) {
            throw new Error('Invalid assistant response');
        }

        const effectiveRole = typeof data.role_context === 'string' ? data.role_context : roleContext;
        return {
            reply: data.reply.trim(),
            roleContext: effectiveRole,
            navigationLinks: filterNavigationLinks(data.navigation_links, effectiveRole),
            data: data.data || null,
        };
    } catch (err) {
        if (err?.message === 'Invalid assistant response') {
            throw new Error('Received an unexpected response from the assistant. Please try again.');
        }
        throw new Error(toFriendlyChatError(err));
    }
}
