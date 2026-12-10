import React, { useState, useEffect, useRef, useCallback } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Send, MessageSquare, Sparkles } from 'lucide-react';
import api, {
  cachedGet,
  getCachedSnapshot,
  setCachedSnapshot,
  getWebSocketUrl,
} from '../services/api';
import { useAuth } from '../context/AuthContext';
import { useNotifications } from '../context/NotificationContext';
import EmptyState from '../components/EmptyState';

export default function MessagesPage() {
  const { user, token } = useAuth();
  const { fetchUnreadCount } = useNotifications();
  const [searchParams] = useSearchParams();
  const requestedConvId = searchParams.get('conversation_id');

  const initialConvs = getCachedSnapshot('/chat/conversations');
  const initialActive = (() => {
    if (!initialConvs?.length) return null;
    if (requestedConvId) {
      return initialConvs.find((c) => c.id === Number(requestedConvId)) || initialConvs[0];
    }
    return initialConvs[0];
  })();

  const [conversations, setConversations] = useState(initialConvs || []);
  const [activeConv, setActiveConv] = useState(initialActive);
  const [messages, setMessages] = useState(() =>
    initialActive ? getCachedSnapshot(`/chat/conversations/${initialActive.id}/messages`) || [] : []
  );
  const [messagesLoading, setMessagesLoading] = useState(() =>
    Boolean(initialActive && !getCachedSnapshot(`/chat/conversations/${initialActive.id}/messages`))
  );
  const [inputText, setInputText] = useState('');
  const [sendError, setSendError] = useState('');
  const [loading, setLoading] = useState(!initialConvs);
  const [isNearBottom, setIsNearBottom] = useState(true);
  const [wsConnected, setWsConnected] = useState(false);

  const messagesEndRef = useRef(null);
  const messageContainerRef = useRef(null);
  const isNearBottomRef = useRef(true);
  const shouldScrollToBottomRef = useRef(true);
  const activeConvIdRef = useRef(initialActive?.id || null);
  const messagesRef = useRef(messages);
  messagesRef.current = messages;

  useEffect(() => {
    activeConvIdRef.current = activeConv?.id || null;
  }, [activeConv?.id]);

  const scrollToBottom = (behavior = 'smooth') => {
    const container = messageContainerRef.current;
    if (container) {
      if (typeof container.scrollTo === 'function') {
        container.scrollTo({
          top: container.scrollHeight,
          behavior,
        });
      } else {
        container.scrollTop = container.scrollHeight;
      }
    }
  };

  const handleScroll = () => {
    const container = messageContainerRef.current;
    if (!container) return;
    const threshold = 120;
    const near = container.scrollHeight - container.scrollTop - container.clientHeight <= threshold;
    isNearBottomRef.current = near;
    setIsNearBottom((prev) => (prev !== near ? near : prev));
  };

  const handleSelectConv = (conv) => {
    if (activeConv?.id === conv.id) return;
    setSendError('');
    setActiveConv(conv);

    // Hydrate messages from cache immediately so switching threads feels instant
    const cachedMsgs = getCachedSnapshot(`/chat/conversations/${conv.id}/messages`);
    if (cachedMsgs) {
      setMessages(cachedMsgs);
      setMessagesLoading(false);
    } else {
      setMessages([]);
      setMessagesLoading(true);
    }
  };

  const fetchConversations = useCallback(async () => {
    try {
      const convList = await cachedGet('/chat/conversations');
      setConversations(convList);

      if (convList.length > 0) {
        if (requestedConvId) {
          const found = convList.find((c) => c.id === Number(requestedConvId));
          const next = found || convList[0];
          setActiveConv(next);
          const cached = getCachedSnapshot(`/chat/conversations/${next.id}/messages`);
          if (cached) {
            setMessages(cached);
            setMessagesLoading(false);
          }
        } else if (!activeConvIdRef.current) {
          setActiveConv(convList[0]);
          const cached = getCachedSnapshot(`/chat/conversations/${convList[0].id}/messages`);
          if (cached) {
            setMessages(cached);
            setMessagesLoading(false);
          }
        }

        // Prefetch top 2 conversation threads silently in the background
        convList.slice(0, 2).forEach((c) => {
          cachedGet(`/chat/conversations/${c.id}/messages`).catch(() => {});
        });
      }
    } catch (err) {
      console.error('Failed to load conversations:', err);
    } finally {
      setLoading(false);
    }
  }, [requestedConvId]);

  const fetchMessages = useCallback(async (convId, { incremental = false } = {}) => {
    try {
      const currentMsgs = messagesRef.current || [];
      const lastConfirmed = [...currentMsgs].reverse().find((m) => m.id > 0);
      const useAfterId = incremental && lastConfirmed?.id;

      let incomingData;
      if (useAfterId) {
        const res = await api.get(`/chat/conversations/${convId}/messages`, {
          params: { after_id: lastConfirmed.id },
        });
        incomingData = res.data || [];
        if (incomingData.length === 0) {
          return;
        }
      } else {
        incomingData = await cachedGet(`/chat/conversations/${convId}/messages`, {}, { force: true });
      }

      if (activeConvIdRef.current !== convId) return;

      let updatedList = null;
      setMessages((prev) => {
        if (useAfterId) {
          const existingIds = new Set(prev.map((m) => m.id));
          const freshOnly = incomingData.filter((m) => !existingIds.has(m.id));
          if (freshOnly.length === 0) return prev;
          updatedList = [...prev, ...freshOnly];
          return updatedList;
        }

        // Merge any pending optimistic messages not yet persisted
        const optimisticPending = prev.filter((m) => m._optimistic);
        const merged = optimisticPending.length > 0 ? [...incomingData, ...optimisticPending] : incomingData;

        if (
          prev.length === merged.length &&
          prev.length > 0 &&
          prev[prev.length - 1]?.id === merged[merged.length - 1]?.id
        ) {
          return prev;
        }
        updatedList = merged;
        return merged;
      });

      if (updatedList) {
        setCachedSnapshot(`/chat/conversations/${convId}/messages`, updatedList.filter((m) => !m._optimistic));
      }

      // Only clear sidebar unread and refresh global badge when unread messages were cleared
      let hadUnread = false;
      setConversations((prev) => {
        const next = prev.map((c) => {
          if (c.id === convId && c.unread_count > 0) {
            hadUnread = true;
            return { ...c, unread_count: 0 };
          }
          return c;
        });
        if (hadUnread) {
          setCachedSnapshot('/chat/conversations', next);
        }
        return hadUnread ? next : prev;
      });

      if ((hadUnread || (useAfterId && incomingData.some((m) => !m.is_me))) && typeof fetchUnreadCount === 'function') {
        fetchUnreadCount();
      }
    } catch (err) {
      console.error('Failed to fetch messages:', err);
    } finally {
      if (activeConvIdRef.current === convId) {
        setMessagesLoading(false);
      }
    }
  }, [fetchUnreadCount]);

  useEffect(() => {
    fetchConversations();
  }, [fetchConversations]);

  // Real-time WebSocket stream for instant incoming messages
  useEffect(() => {
    const authToken = token || localStorage.getItem('jobhub_token');
    const wsUrl = getWebSocketUrl(user?.id, authToken);
    if (!wsUrl) return;

    let ws = null;
    let pingTimer = null;
    let reconnectTimer = null;
    let closedByCleanup = false;

    const connect = () => {
      if (closedByCleanup) return;
      try {
        ws = new WebSocket(wsUrl);
      } catch {
        return;
      }

      ws.onopen = () => {
        setWsConnected(true);
        pingTimer = setInterval(() => {
          if (ws?.readyState === WebSocket.OPEN) {
            ws.send(JSON.stringify({ type: 'PING' }));
          }
        }, 25000);
      };

      ws.onmessage = (event) => {
        try {
          const payload = JSON.parse(event.data);
          if (payload?.type !== 'NEW_MESSAGE' || !payload?.message) return;

          const incomingMsg = payload.message;
          const convId = payload.conversation_id;

          // Update active conversation thread immediately
          if (activeConvIdRef.current === convId) {
            setMessages((prev) => {
              if (prev.some((m) => m.id === incomingMsg.id)) return prev;
              const next = [...prev, incomingMsg];
              setCachedSnapshot(`/chat/conversations/${convId}/messages`, next.filter((m) => !m._optimistic));
              return next;
            });
            // Mark newly received message read quietly if tab is active
            api.get(`/chat/conversations/${convId}/messages`, {
              params: { after_id: Math.max(0, incomingMsg.id - 1) },
            }).catch(() => {});
          }

          // Update sidebar conversation preview & ordering immediately
          setConversations((prev) => {
            const target = prev.find((c) => c.id === convId);
            if (!target) {
              fetchConversations();
              return prev;
            }
            const isViewing = activeConvIdRef.current === convId;
            const updatedConv = {
              ...target,
              unread_count: isViewing ? 0 : (target.unread_count || 0) + 1,
              last_message: incomingMsg,
              updated_at: incomingMsg.created_at || new Date().toISOString(),
            };
            const nextList = [updatedConv, ...prev.filter((c) => c.id !== convId)];
            setCachedSnapshot('/chat/conversations', nextList);
            return nextList;
          });

          if (activeConvIdRef.current !== convId && typeof fetchUnreadCount === 'function') {
            fetchUnreadCount();
          }
        } catch {
          // ignore malformed WS frame
        }
      };

      ws.onclose = () => {
        setWsConnected(false);
        if (pingTimer) clearInterval(pingTimer);
        if (!closedByCleanup) {
          reconnectTimer = setTimeout(connect, 4000);
        }
      };

      ws.onerror = () => {
        ws?.close();
      };
    };

    connect();

    return () => {
      closedByCleanup = true;
      setWsConnected(false);
      if (pingTimer) clearInterval(pingTimer);
      if (reconnectTimer) clearTimeout(reconnectTimer);
      if (ws) ws.close();
    };
  }, [user?.id, token, fetchConversations, fetchUnreadCount]);

  useEffect(() => {
    if (!activeConv?.id) return;
    const convId = activeConv.id;
    shouldScrollToBottomRef.current = true;
    isNearBottomRef.current = true;
    setIsNearBottom(true);

    fetchMessages(convId, { incremental: false });

    // Lightweight incremental fallback polling (slower when WebSocket is connected)
    const pollMs = wsConnected ? 15000 : 6000;
    const interval = setInterval(() => {
      if (document.visibilityState === 'visible') {
        fetchMessages(convId, { incremental: true });
      }
    }, pollMs);

    return () => clearInterval(interval);
  }, [activeConv?.id, wsConnected, fetchMessages]);

  useEffect(() => {
    if (messages.length === 0) return;
    if (shouldScrollToBottomRef.current || isNearBottomRef.current) {
      const behavior = shouldScrollToBottomRef.current ? 'auto' : 'smooth';
      const timer = setTimeout(() => {
        scrollToBottom(behavior);
        shouldScrollToBottomRef.current = false;
      }, 30);
      return () => clearTimeout(timer);
    }
  }, [messages]);

  const handleSendMessage = async (e) => {
    e.preventDefault();
    if (!inputText.trim() || !activeConv) return;

    const convId = activeConv.id;
    const content = inputText.trim();
    const tempId = -Date.now() - Math.floor(Math.random() * 1000);
    const nowIso = new Date().toISOString();

    const optimisticMsg = {
      id: tempId,
      conversation_id: convId,
      sender_id: user?.id,
      is_me: true,
      content,
      is_read: false,
      created_at: nowIso,
      _optimistic: true,
    };

    // Optimistic instant UI update (0ms wait)
    setSendError('');
    setInputText('');
    shouldScrollToBottomRef.current = true;
    isNearBottomRef.current = true;
    setIsNearBottom(true);

    setMessages((prev) => [...prev, optimisticMsg]);
    setConversations((prev) => {
      const target = prev.find((c) => c.id === convId);
      if (!target) return prev;
      const updated = {
        ...target,
        last_message: { content, sender_id: user?.id, created_at: nowIso },
        updated_at: nowIso,
      };
      const next = [updated, ...prev.filter((c) => c.id !== convId)];
      setCachedSnapshot('/chat/conversations', next);
      return next;
    });

    try {
      const res = await api.post(`/chat/conversations/${convId}/messages`, { content });
      const savedMsg = res.data;

      setMessages((prev) => {
        const next = prev.map((m) => (m.id === tempId ? savedMsg : m));
        setCachedSnapshot(`/chat/conversations/${convId}/messages`, next.filter((m) => !m._optimistic));
        return next;
      });
    } catch (err) {
      setMessages((prev) => prev.filter((m) => m.id !== tempId));
      setInputText((prev) => prev || content);
      setSendError('Could not deliver message. Please try again.');
    }
  };

  const isRecruiter = user?.role === 'RECRUITER';

  if (loading) {
    return <div className="max-w-[1280px] mx-auto py-16 text-center text-xs text-secondary animate-pulse">Loading messaging center...</div>;
  }

  if (conversations.length === 0) {
    return (
      <div className="max-w-[1280px] mx-auto px-6 py-12">
        <EmptyState
          icon={MessageSquare}
          title="No Active Conversations"
          description={
            isRecruiter
              ? "When applicants connect or you initiate discussions with candidates, channels will appear here."
              : "When you apply for opportunities or reach out to recruiters, direct messaging will appear here."
          }
          actionLabel={isRecruiter ? "Review Dashboard" : "Find Opportunities"}
          actionLink={isRecruiter ? "/" : "/jobs"}
        />
      </div>
    );
  }

  return (
    <div className="max-w-[1280px] mx-auto px-6 py-8">
      <div className="bg-white rounded-[16px] border border-[#E2E8F0] shadow-[0_4px_20px_-2px_rgba(0,0,0,0.05)] overflow-hidden flex flex-col md:flex-row h-[75vh]">
        
        {/* Left: Channels Sidebar */}
        <div className="w-full md:w-80 border-r border-[#E2E8F0] flex flex-col bg-[#F8FAFC]">
          <div className="p-4 border-b border-[#E2E8F0] bg-white">
            <h2 className="text-sm font-bold text-[#0F172A]">Direct Messages</h2>
            <p className="text-[11px] text-[#64748B]">Persistent recruiter-candidate channels</p>
          </div>

          <div className="flex-1 overflow-y-auto divide-y divide-slate-100">
            {conversations.map((conv) => {
              const isActive = activeConv?.id === conv.id;
              const otherParty = conv.other_party_name 
                || (isRecruiter ? conv.seeker_name : conv.recruiter_name)
                || conv.participant?.full_name 
                || 'Direct Channel';

              const lastMsgText = typeof conv.last_message === 'object' && conv.last_message !== null
                ? conv.last_message.content
                : (typeof conv.last_message === 'string' ? conv.last_message : 'Channel opened');

              const formattedTime = conv.updated_at 
                ? new Date(conv.updated_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
                : '';

              return (
                <div
                  key={conv.id}
                  onClick={() => handleSelectConv(conv)}
                  className={`p-4 cursor-pointer transition-colors ${
                    isActive ? 'bg-white border-l-4 border-l-[#4F46E5]' : 'hover:bg-slate-100'
                  }`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="flex items-center gap-1.5 min-w-0">
                      <p className="font-bold text-xs text-[#0F172A] line-clamp-1">{otherParty}</p>
                      {conv.unread_count > 0 && !isActive && (
                        <span className="min-w-[16px] h-4 px-1 rounded-full bg-[#F97316] text-white text-[10px] font-bold inline-flex items-center justify-center flex-shrink-0 animate-pulse shadow-xs">
                          {conv.unread_count > 9 ? '9+' : conv.unread_count}
                        </span>
                      )}
                    </div>
                    <span className="text-[10px] text-[#64748B] flex-shrink-0">
                      {formattedTime}
                    </span>
                  </div>
                  <p className="text-[11px] text-[#4F46E5] font-semibold mt-0.5 line-clamp-1">{conv.job_title || 'General Inquiry'}</p>
                  <p className="text-[11px] text-[#64748B] mt-1 line-clamp-1">{lastMsgText}</p>
                </div>
              );
            })}
          </div>
        </div>

        {/* Right: Message Window */}
        <div className="flex-1 flex flex-col bg-white relative">
          
          {/* Persistent Job Context Header */}
          {activeConv && (
            <div className="p-4 border-b border-[#E2E8F0] bg-slate-50 flex items-center justify-between">
              <div>
                <h3 className="text-sm font-bold text-[#0F172A]">
                  {activeConv.other_party_name 
                    || (isRecruiter ? activeConv.seeker_name : activeConv.recruiter_name)
                    || activeConv.participant?.full_name 
                    || 'Direct Channel'}
                </h3>
                <p className="text-xs text-[#4F46E5] font-semibold">
                  {activeConv.job_title || 'General Inquiry'} {activeConv.company_name ? `· ${activeConv.company_name}` : ''}
                </p>
              </div>

              <div className="flex items-center gap-1.5 px-3 py-1 rounded-full bg-[#ECFEFF] text-[#0E7490] border border-[#A5F3FC] text-xs font-bold">
                <Sparkles className="w-3.5 h-3.5 text-[#06B6D4]" />
                <span>{wsConnected ? 'Live Connected' : 'Context Connected'}</span>
              </div>
            </div>
          )}

          {/* Messages Feed */}
          <div
            ref={messageContainerRef}
            onScroll={handleScroll}
            className="flex-1 overflow-y-auto p-6 space-y-3 bg-[#F8FAFC]"
          >
            {messagesLoading && messages.length === 0 ? (
              <div className="space-y-3 animate-pulse py-4">
                <div className="h-10 w-56 bg-slate-200 rounded-xl" />
                <div className="h-10 w-64 bg-indigo-100 rounded-xl ml-auto" />
                <div className="h-10 w-48 bg-slate-200 rounded-xl" />
              </div>
            ) : (
              messages.map((msg) => {
                const isMine = msg.sender_id === user?.id || msg.is_me;
                const msgTime = msg.created_at 
                  ? new Date(msg.created_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) 
                  : '';
                return (
                  <div
                    key={msg.id}
                    className={`flex flex-col ${isMine ? 'items-end' : 'items-start'}`}
                  >
                    <div
                      className={`max-w-md p-3.5 rounded-[14px] text-xs leading-relaxed transition-opacity ${
                        isMine
                          ? `bg-[#4F46E5] text-white rounded-br-xs shadow-xs ${msg._optimistic ? 'opacity-80' : ''}`
                          : 'bg-white text-[#0F172A] border border-[#E2E8F0] rounded-bl-xs shadow-xs'
                      }`}
                    >
                      {msg.content}
                    </div>
                    <span className="text-[10px] text-[#64748B] mt-1 px-1">
                      {msg._optimistic ? 'Sending...' : msgTime}
                    </span>
                  </div>
                );
              })
            )}
            <div ref={messagesEndRef} />
          </div>

          {/* Jump to latest button if user scrolled up */}
          {!isNearBottom && (
            <button
              type="button"
              onClick={() => {
                isNearBottomRef.current = true;
                setIsNearBottom(true);
                scrollToBottom('smooth');
              }}
              className="absolute bottom-20 right-8 bg-white border border-[#E2E8F0] shadow-md hover:bg-slate-50 text-[#4F46E5] text-xs font-semibold px-3 py-1.5 rounded-full flex items-center gap-1.5 transition-all cursor-pointer z-10"
            >
              <span>Jump to latest</span>
              <span>↓</span>
            </button>
          )}

          {sendError && (
            <div className="px-4 py-1.5 bg-red-50 border-t border-red-200 text-red-700 text-[11px] font-medium">
              {sendError}
            </div>
          )}

          {/* Input Box */}
          <form onSubmit={handleSendMessage} className="p-4 border-t border-[#E2E8F0] bg-white flex items-center gap-3">
            <input
              type="text"
              value={inputText}
              onChange={(e) => setInputText(e.target.value)}
              placeholder="Type your message or schedule inquiry..."
              className="flex-1 px-4 py-2.5 text-xs rounded-[10px] border border-[#E2E8F0] bg-[#F8FAFC] focus-ring text-[#0F172A]"
            />
            <button
              type="submit"
              disabled={!inputText.trim()}
              className="px-5 py-2.5 rounded-[10px] bg-[#4F46E5] hover:bg-[#4338CA] text-white text-xs font-bold transition-colors flex items-center gap-1.5 disabled:opacity-50"
            >
              <Send className="w-3.5 h-3.5" />
              Send
            </button>
          </form>

        </div>

      </div>
    </div>
  );
}
