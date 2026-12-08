/**
 * Lightweight Stale-While-Revalidate (SWR) in-memory cache with token isolation
 * and in-flight request deduplication for instant page-to-page navigation.
 */

const cacheStore = new Map();
const inFlightRequests = new Map();

// Data younger than FRESH_TTL_MS skips redundant background refetches during rapid navigation
const DEFAULT_FRESH_TTL_MS = 15000;
// Maximum age before cached entry is considered expired
const MAX_CACHE_AGE_MS = 5 * 60 * 1000;

function getTokenScope() {
  try {
    const tok = localStorage.getItem('jobhub_token');
    return tok ? tok.slice(-16) : 'anon';
  } catch {
    return 'anon';
  }
}

export function getCacheKey(url, params) {
  const scope = getTokenScope();
  if (!params || Object.keys(params).length === 0) {
    return `${scope}:${url}`;
  }
  const sorted = Object.keys(params)
    .sort()
    .filter((k) => params[k] !== undefined && params[k] !== null && params[k] !== '')
    .map((k) => `${k}=${String(params[k])}`)
    .join('&');
  return sorted ? `${scope}:${url}?${sorted}` : `${scope}:${url}`;
}

export function getCachedEntry(key) {
  const entry = cacheStore.get(key);
  if (!entry) return null;
  const age = Date.now() - entry.timestamp;
  if (age > MAX_CACHE_AGE_MS) {
    cacheStore.delete(key);
    return null;
  }
  return {
    data: entry.data,
    isFresh: age < DEFAULT_FRESH_TTL_MS,
    timestamp: entry.timestamp,
  };
}

export function setCachedEntry(key, data) {
  cacheStore.set(key, {
    data,
    timestamp: Date.now(),
  });
}

export function dedupeRequest(key, fetcher) {
  if (inFlightRequests.has(key)) {
    return inFlightRequests.get(key);
  }
  const promise = Promise.resolve()
    .then(fetcher)
    .finally(() => {
      inFlightRequests.delete(key);
    });
  inFlightRequests.set(key, promise);
  return promise;
}

export function invalidateCachePrefixes(prefixes = []) {
  if (!prefixes.length) return;
  for (const key of Array.from(cacheStore.keys())) {
    const colonIdx = key.indexOf(':');
    const urlPart = colonIdx >= 0 ? key.slice(colonIdx + 1) : key;
    if (prefixes.some((p) => urlPart.startsWith(p))) {
      cacheStore.delete(key);
    }
  }
}

export function invalidateForMutationUrl(url = '') {
  if (!url) return;
  if (url.includes('/jobs')) {
    invalidateCachePrefixes(['/jobs', '/seekers/dashboard-summary', '/recruiter/dashboard']);
  } else if (url.includes('/applications')) {
    invalidateCachePrefixes(['/applications', '/seekers/dashboard-summary', '/recruiter/dashboard', '/jobs']);
  } else if (url.includes('/seekers/profile') || url.includes('/resume')) {
    invalidateCachePrefixes(['/seekers/profile', '/seekers/dashboard-summary', '/jobs', '/notifications/preferences']);
  } else if (url.includes('/recruiter/profile') || url.includes('/recruiter/company-logo')) {
    invalidateCachePrefixes(['/recruiter/profile', '/recruiter/dashboard', '/jobs', '/notifications/preferences']);
  } else if (url.includes('/notifications/preferences')) {
    invalidateCachePrefixes(['/notifications/preferences', '/seekers/dashboard-summary']);
  } else if (url.includes('/notifications')) {
    invalidateCachePrefixes(['/notifications']);
  } else if (url.includes('/chat')) {
    invalidateCachePrefixes(['/chat', '/notifications/unread-count']);
  }
}

export function clearAllCache() {
  cacheStore.clear();
  inFlightRequests.clear();
}
