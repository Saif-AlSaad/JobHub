import { cachedGet } from './api';

/**
 * Lazy page chunk loaders shared with App.jsx for code-splitting and hover/idle preloading.
 */
export const pageLoaders = {
  LoginPage: () => import('../pages/LoginPage'),
  RegisterPage: () => import('../pages/RegisterPage'),
  VerifyEmailPage: () => import('../pages/VerifyEmailPage'),
  JobSeekerDashboard: () => import('../pages/JobSeekerDashboard'),
  RecruiterDashboard: () => import('../pages/RecruiterDashboard'),
  AdminDashboard: () => import('../pages/AdminDashboard'),
  JobsSearchPage: () => import('../pages/JobsSearchPage'),
  JobDetailsPage: () => import('../pages/JobDetailsPage'),
  ApplicationsTrackerPage: () => import('../pages/ApplicationsTrackerPage'),
  ProfilePage: () => import('../pages/ProfilePage'),
  MessagesPage: () => import('../pages/MessagesPage'),
  NotificationsPage: () => import('../pages/NotificationsPage'),
  PostJobPage: () => import('../pages/PostJobPage'),
  ProfileSetupPage: () => import('../pages/ProfileSetupPage'),
  ResumeUploadPage: () => import('../pages/ResumeUploadPage'),
  UpdateProfilePage: () => import('../pages/UpdateProfilePage'),
};

const prefetchedChunks = new Set();

function preloadChunk(key) {
  const loader = pageLoaders[key];
  if (!loader || prefetchedChunks.has(key)) return;
  prefetchedChunks.add(key);
  loader().catch(() => {
    prefetchedChunks.delete(key);
  });
}

/**
 * Preloads both the route JS bundle and API data when hovering/focusing navigation items.
 */
export function prefetchRoute(path, role = 'JOB_SEEKER') {
  if (path === '/') {
    if (role === 'RECRUITER') {
      preloadChunk('RecruiterDashboard');
      cachedGet('/recruiter/dashboard').catch(() => {});
    } else if (role === 'ADMIN') {
      preloadChunk('AdminDashboard');
      cachedGet('/admin/stats').catch(() => {});
    } else {
      preloadChunk('JobSeekerDashboard');
      cachedGet('/seekers/dashboard-summary').catch(() => {});
    }
    return;
  }

  if (path.startsWith('/jobs')) {
    preloadChunk('JobsSearchPage');
    cachedGet('/jobs/', { params: { sort_by: 'best_match' } }).catch(() => {});
  } else if (path.startsWith('/applications')) {
    preloadChunk('ApplicationsTrackerPage');
    cachedGet('/applications/my').catch(() => {});
  } else if (path.startsWith('/messages')) {
    preloadChunk('MessagesPage');
    cachedGet('/chat/conversations')
      .then((convs) => {
        if (Array.isArray(convs) && convs.length > 0) {
          cachedGet(`/chat/conversations/${convs[0].id}/messages`).catch(() => {});
        }
      })
      .catch(() => {});
  } else if (path.startsWith('/profile')) {
    preloadChunk('ProfilePage');
    const profileUrl = role === 'RECRUITER' ? '/recruiter/profile' : '/seekers/profile';
    cachedGet(profileUrl).catch(() => {});
    cachedGet('/notifications/preferences').catch(() => {});
  } else if (path.startsWith('/recruiter/post-job')) {
    preloadChunk('PostJobPage');
  } else if (path.startsWith('/notifications')) {
    preloadChunk('NotificationsPage');
    cachedGet('/notifications/').catch(() => {});
  }
}

/**
 * Silently warms sibling routes and data in the background once the user is authenticated.
 */
export function prefetchWorkspaceForRole(role = 'JOB_SEEKER') {
  const routes =
    role === 'RECRUITER'
      ? ['/jobs', '/messages', '/profile', '/recruiter/post-job']
      : role === 'ADMIN'
      ? ['/jobs', '/messages']
      : ['/jobs', '/applications', '/messages', '/profile'];

  routes.forEach((route, idx) => {
    setTimeout(() => {
      prefetchRoute(route, role);
    }, 350 + idx * 250);
  });
}
