import React, { useEffect, useRef, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { FiMessageCircle } from 'react-icons/fi';
import { MdArrowForward, MdClose, MdDeleteOutline, MdSend } from 'react-icons/md';
import { getAuthSnapshot, sendChatbotMessage } from '../utils/chatbotApi';

const SESSION_STORAGE_KEY = 'mumbai_civic_assistant_session_v1';
const MAX_STORED_MESSAGES = 20;
const MAX_API_HISTORY = 10;

const WELCOME_MESSAGE =
    "Hello! I'm your Mumbai Civic Assistant. I can help you understand the portal, navigate its features, and get guidance regarding civic issues.\n\nHow can I help you today?";

const SUGGESTED_QUESTIONS_BY_ROLE = {
    guest: [
        'How do I report a civic issue?',
        'How can I track my complaint?',
        'What can I do on this portal?',
        'How does the Admin dashboard work?',
        'How can NGOs use this platform?',
    ],
    citizen: [
        'Show my complaints',
        'Summarize my complaint history',
        'How do I report a civic issue?',
        'How can I track my complaint?',
        'What can I do on this portal?',
    ],
    authority: [
        'Show overall complaint statistics',
        'What are the recurring civic issues?',
        'Show recent open complaints',
        'How does the Admin dashboard work?',
    ],
    ngo: [
        'Show issues available for my NGO',
        'Summarize accessible complaint stats',
        'What are the recurring civic problems?',
        'How can NGOs use this platform?',
    ],
};

function createWelcomeState() {
    return [
        {
            id: 'welcome',
            role: 'assistant',
            content: WELCOME_MESSAGE,
            navigationLinks: [],
            data: null,
        },
    ];
}

function loadSession(identityKey) {
    try {
        const raw = sessionStorage.getItem(SESSION_STORAGE_KEY);
        if (!raw) return createWelcomeState();
        const parsed = JSON.parse(raw);
        if (
            parsed &&
            parsed.identityKey === identityKey &&
            Array.isArray(parsed.messages) &&
            parsed.messages.length > 0
        ) {
            return parsed.messages.slice(-MAX_STORED_MESSAGES);
        }
    } catch {
        // Ignore corrupt session storage
    }
    return createWelcomeState();
}

function statusModifier(status) {
    const norm = String(status || 'open').toLowerCase().replace(/\s+/g, '-');
    if (norm === 'resolved') return 'resolved';
    if (norm === 'in-progress') return 'in-progress';
    return 'open';
}

function renderDataCards(data, onInspectComplaint, disabled) {
    if (!data) return null;

    const stats = data.stats;
    const complaints = Array.isArray(data.complaints) ? data.complaints : [];

    return (
        <div className="civic-chatbot-data-stack">
            {stats && (
                <div className="civic-chatbot-data-card">
                    <div className="civic-chatbot-data-card-head">
                        <span className="civic-chatbot-data-title">{stats.scope_label}</span>
                        {typeof stats.recurring_count === 'number' && stats.recurring_count > 0 && (
                            <span className="civic-chatbot-mini-pill">
                                {stats.recurring_count} recurring
                            </span>
                        )}
                    </div>

                    <div className="civic-chatbot-kpi-grid">
                        <div className="civic-chatbot-kpi">
                            <span className="civic-chatbot-kpi-val">{stats.total}</span>
                            <span className="civic-chatbot-kpi-lbl">Total</span>
                        </div>
                        <div className="civic-chatbot-kpi civic-chatbot-kpi--open">
                            <span className="civic-chatbot-kpi-val">{stats.open_count}</span>
                            <span className="civic-chatbot-kpi-lbl">Open</span>
                        </div>
                        <div className="civic-chatbot-kpi civic-chatbot-kpi--progress">
                            <span className="civic-chatbot-kpi-val">{stats.in_progress_count}</span>
                            <span className="civic-chatbot-kpi-lbl">In Progress</span>
                        </div>
                        <div className="civic-chatbot-kpi civic-chatbot-kpi--resolved">
                            <span className="civic-chatbot-kpi-val">{stats.resolved_count}</span>
                            <span className="civic-chatbot-kpi-lbl">Resolved</span>
                        </div>
                    </div>

                    {Array.isArray(stats.by_category) && stats.by_category.length > 0 && (
                        <div className="civic-chatbot-breakdown">
                            <span className="civic-chatbot-breakdown-lbl">By category:</span>
                            <div className="civic-chatbot-mini-chips">
                                {stats.by_category.map((c) => (
                                    <span key={c.name} className="civic-chatbot-mini-chip">
                                        {c.name}: <strong>{c.count}</strong>
                                    </span>
                                ))}
                            </div>
                        </div>
                    )}

                    {Array.isArray(stats.top_wards) && stats.top_wards.length > 0 && (
                        <div className="civic-chatbot-breakdown">
                            <span className="civic-chatbot-breakdown-lbl">Top areas:</span>
                            <div className="civic-chatbot-mini-chips">
                                {stats.top_wards.map((w) => (
                                    <span key={w.name} className="civic-chatbot-mini-chip">
                                        {w.name}: <strong>{w.count}</strong>
                                    </span>
                                ))}
                            </div>
                        </div>
                    )}
                </div>
            )}

            {(data.kind === 'empty' || data.kind === 'denied') && data.empty_message && (
                <div
                    className={`civic-chatbot-data-card ${
                        data.kind === 'denied' ? 'civic-chatbot-data-card--denied' : ''
                    }`}
                >
                    <div className="civic-chatbot-data-title">{data.title}</div>
                    <p className="civic-chatbot-empty-text">{data.empty_message}</p>
                </div>
            )}

            {complaints.length > 0 && (
                <div className="civic-chatbot-complaints-list">
                    {complaints.map((item) => (
                        <div key={item.id} className="civic-chatbot-complaint-card">
                            <div className="civic-chatbot-complaint-top">
                                <span
                                    className={`civic-chatbot-status civic-chatbot-status--${statusModifier(
                                        item.status
                                    )}`}
                                >
                                    {item.status}
                                </span>
                                <span className="civic-chatbot-cat-pill">{item.category}</span>
                                {item.impact_priority && (
                                    <span className="civic-chatbot-mini-pill">
                                        {item.impact_priority} impact
                                    </span>
                                )}
                            </div>

                            <p className="civic-chatbot-complaint-desc">
                                {item.detail_view
                                    ? item.description
                                    : item.description.length > 110
                                    ? `${item.description.slice(0, 110)}...`
                                    : item.description}
                            </p>

                            <div className="civic-chatbot-complaint-meta">
                                {item.ward && <span>Ward: {item.ward}</span>}
                                {item.landmark && <span>Landmark: {item.landmark}</span>}
                                {item.department && <span>Dept: {item.department}</span>}
                                {item.assigned_ngo_name && <span>NGO: {item.assigned_ngo_name}</span>}
                                {item.detail_view && item.progress_status && (
                                    <span>Progress: {item.progress_status}</span>
                                )}
                                {item.detail_view && typeof item.upvotes_count === 'number' && (
                                    <span>Upvotes: {item.upvotes_count}</span>
                                )}
                                {item.created_at && <span>Reported: {item.created_at}</span>}
                                {item.resolved_at && <span>Resolved: {item.resolved_at}</span>}
                            </div>

                            {item.resolution_note && (
                                <div className="civic-chatbot-resolution-note">
                                    Resolution note: {item.resolution_note}
                                </div>
                            )}

                            <div className="civic-chatbot-complaint-foot">
                                <span className="civic-chatbot-complaint-id" title={item.id}>
                                    ID: {item.detail_view ? item.id : `...${item.id.slice(-8)}`}
                                </span>
                                {!item.detail_view && (
                                    <button
                                        type="button"
                                        className="civic-chatbot-detail-btn"
                                        disabled={disabled}
                                        onClick={() => onInspectComplaint(item.id)}
                                    >
                                        View details
                                    </button>
                                )}
                            </div>
                        </div>
                    ))}

                    {data.total_matching > complaints.length && (
                        <div className="civic-chatbot-count-note">
                            Showing {complaints.length} of {data.total_matching} matching records.
                        </div>
                    )}
                </div>
            )}
        </div>
    );
}

export default function CivicChatbot() {
    const location = useLocation();
    const navigate = useNavigate();

    const [authSnapshot, setAuthSnapshot] = useState(() => getAuthSnapshot());
    const [isOpen, setIsOpen] = useState(false);
    const [messages, setMessages] = useState(() => loadSession(getAuthSnapshot().identityKey));
    const [input, setInput] = useState('');
    const [loading, setLoading] = useState(false);
    const [errorState, setErrorState] = useState(null); // { message, retryText }

    const messagesEndRef = useRef(null);
    const textareaRef = useRef(null);
    const prevIdentityRef = useRef(authSnapshot.identityKey);

    // Sync role/auth changes across route navigation and storage updates
    useEffect(() => {
        const syncAuth = () => {
            const next = getAuthSnapshot();
            setAuthSnapshot(next);
            if (prevIdentityRef.current !== next.identityKey) {
                prevIdentityRef.current = next.identityKey;
                setMessages(createWelcomeState());
                setErrorState(null);
            }
        };

        syncAuth();
        window.addEventListener('storage', syncAuth);
        return () => window.removeEventListener('storage', syncAuth);
    }, [location.pathname]);

    // Persist recent session messages for current page session
    useEffect(() => {
        try {
            sessionStorage.setItem(
                SESSION_STORAGE_KEY,
                JSON.stringify({
                    identityKey: authSnapshot.identityKey,
                    messages: messages.slice(-MAX_STORED_MESSAGES),
                })
            );
        } catch {
            // Ignore storage quota errors
        }
    }, [messages, authSnapshot.identityKey]);

    // Auto-scroll to newest message
    useEffect(() => {
        if (isOpen) {
            messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
        }
    }, [messages, loading, isOpen, errorState]);

    // Focus input when opened
    useEffect(() => {
        if (isOpen) {
            setTimeout(() => textareaRef.current?.focus(), 60);
        }
    }, [isOpen]);

    // Auto-resize textarea
    useEffect(() => {
        const el = textareaRef.current;
        if (!el) return;
        el.style.height = 'auto';
        const nextHeight = Math.min(el.scrollHeight, 100);
        el.style.height = `${nextHeight}px`;
        el.style.overflowY = el.scrollHeight > 100 ? 'auto' : 'hidden';
    }, [input, isOpen]);

    const hasUserMessages = messages.some((m) => m.role === 'user');
    const suggestedQuestions =
        SUGGESTED_QUESTIONS_BY_ROLE[authSnapshot.roleContext] || SUGGESTED_QUESTIONS_BY_ROLE.guest;

    const getRecentComplaintIds = (sourceMessages) => {
        for (let i = sourceMessages.length - 1; i >= 0; i -= 1) {
            const items = sourceMessages[i]?.data?.complaints;
            if (Array.isArray(items) && items.length > 0) {
                return items.map((c) => c.id).filter(Boolean).slice(0, 10);
            }
        }
        return [];
    };

    const submitQuestion = async (rawText, { skipAppendUser = false } = {}) => {
        const text = rawText.trim();
        if (!text || loading) return;

        setErrorState(null);

        const baseMessages = skipAppendUser
            ? messages
            : [
                  ...messages,
                  {
                      id: `user-${Date.now()}`,
                      role: 'user',
                      content: text,
                      navigationLinks: [],
                      data: null,
                  },
              ];

        if (!skipAppendUser) {
            setMessages(baseMessages.slice(-MAX_STORED_MESSAGES));
            setInput('');
        }

        const historySource = messages.filter((m) => m.id !== 'welcome');
        const historyTrimmed = skipAppendUser ? historySource.slice(0, -1) : historySource;
        const historyPayload = historyTrimmed.slice(-MAX_API_HISTORY).map((m) => ({
            role: m.role,
            content: m.content,
        }));
        const contextComplaintIds = getRecentComplaintIds(historyTrimmed);

        setLoading(true);
        try {
            const response = await sendChatbotMessage({
                message: text,
                history: historyPayload,
                currentPath: location.pathname,
                roleContext: authSnapshot.roleContext,
                contextComplaintIds,
            });

            setMessages((prev) =>
                [
                    ...prev,
                    {
                        id: `assistant-${Date.now()}`,
                        role: 'assistant',
                        content: response.reply,
                        navigationLinks: response.navigationLinks || [],
                        data: response.data || null,
                    },
                ].slice(-MAX_STORED_MESSAGES)
            );
        } catch (err) {
            setErrorState({
                message: err?.message || 'Unable to get a response right now. Please try again.',
                retryText: text,
            });
        } finally {
            setLoading(false);
        }
    };

    const handleSendClick = () => {
        submitQuestion(input);
    };

    const handleKeyDown = (e) => {
        if (e.key === 'Enter' && !e.shiftKey) {
            e.preventDefault();
            submitQuestion(input);
        }
    };

    const handleClearConversation = () => {
        if (loading) return;
        setMessages(createWelcomeState());
        setErrorState(null);
        setInput('');
    };

    const handleNavigate = (path) => {
        if (!path) return;
        navigate(path);
        if (typeof window !== 'undefined' && window.innerWidth <= 640) {
            setIsOpen(false);
        }
    };

    return (
        <div className="civic-chatbot-root">
            {isOpen && (
                <section
                    className="civic-chatbot-window"
                    role="dialog"
                    aria-label="Mumbai Civic Assistant"
                >
                    <header className="civic-chatbot-header">
                        <div className="civic-chatbot-header-info">
                            <div className="civic-chatbot-header-icon" aria-hidden="true">
                                <FiMessageCircle size={18} />
                            </div>
                            <div className="civic-chatbot-header-text">
                                <h2 className="civic-chatbot-title">Mumbai Civic Assistant</h2>
                                <p className="civic-chatbot-subtitle">Your Civic Assistance Guide</p>
                            </div>
                        </div>

                        <div className="civic-chatbot-header-actions">
                            <button
                                type="button"
                                className="civic-chatbot-icon-btn"
                                onClick={handleClearConversation}
                                disabled={loading}
                                title="Clear conversation"
                                aria-label="Clear conversation"
                            >
                                <MdDeleteOutline size={18} />
                            </button>
                            <button
                                type="button"
                                className="civic-chatbot-icon-btn"
                                onClick={() => setIsOpen(false)}
                                title="Close assistant"
                                aria-label="Close assistant"
                            >
                                <MdClose size={19} />
                            </button>
                        </div>
                    </header>

                    <div className="civic-chatbot-messages">
                        {messages.map((msg) => (
                            <div
                                key={msg.id}
                                className={`civic-chatbot-msg-row ${
                                    msg.role === 'user'
                                        ? 'civic-chatbot-msg-row--user'
                                        : 'civic-chatbot-msg-row--assistant'
                                }`}
                            >
                                <div
                                    className={`civic-chatbot-bubble ${
                                        msg.role === 'user'
                                            ? 'civic-chatbot-bubble--user'
                                            : 'civic-chatbot-bubble--assistant'
                                    }`}
                                >
                                    {msg.content}
                                </div>

                                {msg.role === 'assistant' &&
                                    msg.data &&
                                    renderDataCards(
                                        msg.data,
                                        (complaintId) =>
                                            submitQuestion(`Show details of complaint ${complaintId}`),
                                        loading
                                    )}

                                {msg.role === 'assistant' &&
                                    Array.isArray(msg.navigationLinks) &&
                                    msg.navigationLinks.length > 0 && (
                                        <div className="civic-chatbot-nav-links">
                                            {msg.navigationLinks.map((link) => (
                                                <button
                                                    key={link.path}
                                                    type="button"
                                                    className="civic-chatbot-nav-btn"
                                                    onClick={() => handleNavigate(link.path)}
                                                >
                                                    <span>{link.label}</span>
                                                    <MdArrowForward size={14} />
                                                </button>
                                            ))}
                                        </div>
                                    )}
                            </div>
                        ))}

                        {!hasUserMessages && !loading && (
                            <div className="civic-chatbot-suggestions" aria-label="Suggested questions">
                                <div className="civic-chatbot-suggestions-label">Suggested questions</div>
                                <div className="civic-chatbot-chips">
                                    {suggestedQuestions.map((q) => (
                                        <button
                                            key={q}
                                            type="button"
                                            className="civic-chatbot-chip"
                                            onClick={() => submitQuestion(q)}
                                        >
                                            {q}
                                        </button>
                                    ))}
                                </div>
                            </div>
                        )}

                        {loading && (
                            <div className="civic-chatbot-msg-row civic-chatbot-msg-row--assistant">
                                <div
                                    className="civic-chatbot-bubble civic-chatbot-bubble--assistant civic-chatbot-typing"
                                    aria-live="polite"
                                >
                                    <span>Thinking</span>
                                    <span className="civic-chatbot-dots" aria-hidden="true">
                                        <i />
                                        <i />
                                        <i />
                                    </span>
                                </div>
                            </div>
                        )}

                        {errorState && (
                            <div className="civic-chatbot-error" role="alert">
                                <span>{errorState.message}</span>
                                <button
                                    type="button"
                                    className="civic-chatbot-retry-btn"
                                    onClick={() =>
                                        submitQuestion(errorState.retryText, { skipAppendUser: true })
                                    }
                                    disabled={loading}
                                >
                                    Retry
                                </button>
                            </div>
                        )}

                        <div ref={messagesEndRef} />
                    </div>

                    <div className="civic-chatbot-input-bar">
                        <textarea
                            ref={textareaRef}
                            rows={1}
                            className="civic-chatbot-textarea"
                            value={input}
                            onChange={(e) => setInput(e.target.value)}
                            onKeyDown={handleKeyDown}
                            placeholder="Ask a question"
                            maxLength={1000}
                            disabled={loading}
                            aria-label="Message Mumbai Civic Assistant"
                        />
                        <button
                            type="button"
                            className="civic-chatbot-send-btn"
                            onClick={handleSendClick}
                            disabled={loading || !input.trim()}
                            title="Send message"
                            aria-label="Send message"
                        >
                            <MdSend size={18} />
                        </button>
                    </div>
                </section>
            )}

            <button
                type="button"
                className={`civic-chatbot-launcher ${isOpen ? 'is-open' : ''}`}
                onClick={() => setIsOpen((prev) => !prev)}
                aria-label={isOpen ? 'Close Mumbai Civic Assistant' : 'Open Mumbai Civic Assistant'}
                aria-expanded={isOpen}
                title="Mumbai Civic Assistant"
            >
                {isOpen ? <MdClose size={22} /> : <FiMessageCircle size={22} />}
            </button>
        </div>
    );
}
