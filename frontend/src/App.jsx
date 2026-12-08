import React, { useEffect, lazy, Suspense } from 'react';
import { HashRouter, Routes, Route, Navigate, useLocation } from 'react-router-dom';
import { AuthProvider, useAuth } from './context/AuthContext';
import { NotificationProvider } from './context/NotificationContext';
import { warmUpBackend } from './services/api';
import { pageLoaders, prefetchWorkspaceForRole } from './services/prefetch';
import Navbar from './components/Navbar';
import Sidebar from './components/Sidebar';
import Footer from './components/Footer';

// Lazily loaded route chunks for fast initial boot & smooth transitions
const LoginPage = lazy(pageLoaders.LoginPage);
const RegisterPage = lazy(pageLoaders.RegisterPage);
const JobSeekerDashboard = lazy(pageLoaders.JobSeekerDashboard);
const RecruiterDashboard = lazy(pageLoaders.RecruiterDashboard);
const AdminDashboard = lazy(pageLoaders.AdminDashboard);
const JobsSearchPage = lazy(pageLoaders.JobsSearchPage);
const JobDetailsPage = lazy(pageLoaders.JobDetailsPage);
const ApplicationsTrackerPage = lazy(pageLoaders.ApplicationsTrackerPage);
const ProfilePage = lazy(pageLoaders.ProfilePage);
const MessagesPage = lazy(pageLoaders.MessagesPage);
const NotificationsPage = lazy(pageLoaders.NotificationsPage);
const PostJobPage = lazy(pageLoaders.PostJobPage);
const ProfileSetupPage = lazy(pageLoaders.ProfileSetupPage);
const ResumeUploadPage = lazy(pageLoaders.ResumeUploadPage);
const UpdateProfilePage = lazy(pageLoaders.UpdateProfilePage);
const VerifyEmailPage = lazy(pageLoaders.VerifyEmailPage);

function PageTransitionFallback() {
  return (
    <div className="max-w-[1280px] mx-auto px-6 py-10">
      <div className="h-2 w-32 bg-[#E7E5E4] rounded-full animate-pulse mb-4" />
      <div className="h-32 w-full bg-white rounded-2xl border border-[#E7E5E4] animate-pulse" />
    </div>
  );
}

function RoleBasedHome() {
  const { user } = useAuth();
  if (!user) return <Navigate to="/login" replace />;
  if (user.role === 'RECRUITER') return <RecruiterDashboard />;
  if (user.role === 'ADMIN') return <AdminDashboard />;
  return <JobSeekerDashboard />;
}

function RecruiterOnlyRoute({ children }) {
  const { user } = useAuth();
  if (user && user.role === 'JOB_SEEKER') {
    return <Navigate to="/" replace />;
  }
  return children;
}

function ProtectedLayout({ children }) {
  const { user, loading, isProfileComplete } = useAuth();
  const location = useLocation();

  if (loading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-background text-xs font-semibold text-secondary">
        Initializing JobHub...
      </div>
    );
  }

  if (!user) {
    return <Navigate to="/login" replace />;
  }

  const isSeeker = user.role === 'JOB_SEEKER';
  const isRecruiter = user.role === 'RECRUITER';
  const hasResume = Boolean(user.profile?.resume_url || user.profile?.resume_filename);
  const isOnboardingRoute = location.pathname === '/resume-upload' || location.pathname === '/update-profile' || location.pathname === '/profile-setup';

  // Mandatory Onboarding Guards:
  // 1. Job Seeker: Resume Upload -> Update Profile
  if (isSeeker && !isProfileComplete) {
    if (!hasResume && location.pathname !== '/resume-upload') {
      return <Navigate to="/resume-upload" replace />;
    }
    if (hasResume && !isOnboardingRoute) {
      return <Navigate to="/update-profile" replace />;
    }
  } else if (isRecruiter && !isProfileComplete) {
    // 2. Recruiter: Must complete profile before accessing dashboard and other recruiter features
    if (location.pathname !== '/profile') {
      return <Navigate to="/profile" replace />;
    }
  } else if (isOnboardingRoute && (!isSeeker || isProfileComplete)) {
    // If seeker already completed profile (or user is recruiter/admin), redirect to home
    return <Navigate to="/" replace />;
  }

  useEffect(() => {
    if (user && isProfileComplete) {
      prefetchWorkspaceForRole(user.role);
    }
  }, [user?.id, user?.role, isProfileComplete]);

  return (
    <div className="min-h-screen flex flex-col bg-background font-sans">
      <Navbar />
      <main className="flex-1 w-full">
        <Suspense fallback={<PageTransitionFallback />}>
          {children}
        </Suspense>
      </main>
      <Footer />
    </div>
  );
}

export default function App() {
  useEffect(() => {
    warmUpBackend(true);
    const keepAlive = setInterval(() => {
      if (document.visibilityState === 'visible') {
        warmUpBackend(true);
      }
    }, 9 * 60 * 1000);
    return () => clearInterval(keepAlive);
  }, []);

  return (
    <AuthProvider>
      <NotificationProvider>
        <HashRouter>
          <Suspense fallback={<div className="min-h-screen flex items-center justify-center bg-background text-xs font-semibold text-secondary">Loading JobHub...</div>}>
            <Routes>
            {/* Public Auth Routes */}
            <Route path="/login" element={<LoginPage />} />
            <Route path="/register" element={<RegisterPage />} />
            <Route path="/verify-email" element={<VerifyEmailPage />} />

            {/* Protected Routes */}
            <Route
              path="/"
              element={
                <ProtectedLayout>
                  <RoleBasedHome />
                </ProtectedLayout>
              }
            />

            <Route
              path="/jobs"
              element={
                <ProtectedLayout>
                  <JobsSearchPage />
                </ProtectedLayout>
              }
            />

            <Route
              path="/jobs/:id"
              element={
                <ProtectedLayout>
                  <JobDetailsPage />
                </ProtectedLayout>
              }
            />

            <Route
              path="/applications"
              element={
                <ProtectedLayout>
                  <ApplicationsTrackerPage />
                </ProtectedLayout>
              }
            />

            <Route
              path="/profile"
              element={
                <ProtectedLayout>
                  <ProfilePage />
                </ProtectedLayout>
              }
            />

            <Route
              path="/messages"
              element={
                <ProtectedLayout>
                  <MessagesPage />
                </ProtectedLayout>
              }
            />

            <Route
              path="/notifications"
              element={
                <ProtectedLayout>
                  <NotificationsPage />
                </ProtectedLayout>
              }
            />

            <Route
              path="/resume-upload"
              element={
                <ProtectedLayout>
                  <ResumeUploadPage />
                </ProtectedLayout>
              }
            />

            <Route
              path="/update-profile"
              element={
                <ProtectedLayout>
                  <UpdateProfilePage />
                </ProtectedLayout>
              }
            />

            <Route
              path="/profile-setup"
              element={
                <ProtectedLayout>
                  <UpdateProfilePage />
                </ProtectedLayout>
              }
            />

            <Route
              path="/recruiter/post-job"
              element={
                <ProtectedLayout>
                  <RecruiterOnlyRoute>
                    <PostJobPage />
                  </RecruiterOnlyRoute>
                </ProtectedLayout>
              }
            />

            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
          </Suspense>
        </HashRouter>
      </NotificationProvider>
    </AuthProvider>
  );
}
