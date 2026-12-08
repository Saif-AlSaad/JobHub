import React, { createContext, useContext, useState, useEffect, useCallback, useRef } from 'react';
import api, { cachedGet } from '../services/api';
import { useAuth } from './AuthContext';

const NotificationContext = createContext(null);

export const NotificationProvider = ({ children }) => {
  const { user } = useAuth();
  const [notifications, setNotifications] = useState([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [unreadMessageCount, setUnreadMessageCount] = useState(0);
  const [loading, setLoading] = useState(false);
  const lastNotifFetchRef = useRef(0);
  const inflightNotifRef = useRef(null);

  const fetchUnreadCount = useCallback(async () => {
    if (!user) return;
    try {
      const res = await api.get('/notifications/unread-count');
      setUnreadCount(res.data.unread_count ?? 0);
      if (res.data.unread_message_count !== undefined) {
        setUnreadMessageCount(res.data.unread_message_count);
      } else {
        const chatRes = await api.get('/chat/unread-count');
        setUnreadMessageCount(chatRes.data.unread_count ?? 0);
      }
    } catch (err) {
      console.error('Error fetching unread count:', err);
    }
  }, [user]);

  const fetchNotifications = useCallback(async (force = false) => {
    if (!user) return;
    // Deduplicate concurrent & recent notification fetches across page transitions
    if (inflightNotifRef.current) {
      return inflightNotifRef.current;
    }
    const now = Date.now();
    if (!force && now - lastNotifFetchRef.current < 15000 && notifications.length > 0) {
      return;
    }
    setLoading(notifications.length === 0);
    const promise = cachedGet('/notifications/', {}, { force })
      .then((data) => {
        lastNotifFetchRef.current = Date.now();
        setNotifications(data);
        const unread = data.filter((n) => !n.is_read).length;
        setUnreadCount(unread);
      })
      .catch((err) => {
        console.error('Error fetching notifications:', err);
      })
      .finally(() => {
        inflightNotifRef.current = null;
        setLoading(false);
      });
    inflightNotifRef.current = promise;
    return promise;
  }, [user, notifications.length]);

  const markAsRead = async (notifId) => {
    try {
      await api.put(`/notifications/${notifId}/read`);
      setNotifications((prev) =>
        prev.map((n) => (n.id === notifId ? { ...n, is_read: true } : n))
      );
      setUnreadCount((prev) => Math.max(0, prev - 1));
    } catch (err) {
      console.error('Error marking notification as read:', err);
    }
  };

  const markAllAsRead = async () => {
    try {
      await api.put('/notifications/mark-all-read');
      setNotifications((prev) => prev.map((n) => ({ ...n, is_read: true })));
      setUnreadCount(0);
    } catch (err) {
      console.error('Error marking all as read:', err);
    }
  };

  const markMessagesAsRead = useCallback(() => {
    setUnreadMessageCount(0);
  }, []);

  // Periodic visibility-aware polling for notifications and unread messages
  useEffect(() => {
    if (!user) {
      setNotifications([]);
      setUnreadCount(0);
      setUnreadMessageCount(0);
      lastNotifFetchRef.current = 0;
      return;
    }

    fetchUnreadCount();
    const interval = setInterval(() => {
      if (document.visibilityState === 'visible') {
        fetchUnreadCount();
      }
    }, 15000);

    const handleVisibility = () => {
      if (document.visibilityState === 'visible') {
        fetchUnreadCount();
      }
    };
    document.addEventListener('visibilitychange', handleVisibility);

    return () => {
      clearInterval(interval);
      document.removeEventListener('visibilitychange', handleVisibility);
    };
  }, [user, fetchUnreadCount]);

  return (
    <NotificationContext.Provider
      value={{
        notifications,
        unreadCount,
        unreadMessageCount,
        loading,
        fetchNotifications,
        fetchUnreadCount,
        markAsRead,
        markAllAsRead,
        markMessagesAsRead,
        setUnreadMessageCount,
      }}
    >
      {children}
    </NotificationContext.Provider>
  );
};

export const useNotifications = () => {
  const context = useContext(NotificationContext);
  if (!context) {
    throw new Error('useNotifications must be used within a NotificationProvider');
  }
  return context;
};
