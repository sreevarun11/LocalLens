import React from 'react';
import { Routes, Route, Link, Navigate } from 'react-router-dom';
import { AuthProvider } from './context/AuthContext';
import { Navbar } from './components/common/Navbar';

// Core Pages
import { LandingPage } from './pages/LandingPage';
const ExplorePage = React.lazy(() => import('./pages/ExplorePage').then(m => ({default: m.ExplorePage})));
const ComparePage = React.lazy(() => import('./pages/ComparePage').then(m => ({default: m.ComparePage})));
const DataSourcesPage = React.lazy(() => import('./pages/DataSourcesPage').then(m => ({default: m.DataSourcesPage})));
const HowItWorksPage = React.lazy(() => import('./pages/HowItWorksPage').then(m => ({default: m.HowItWorksPage})));

// Reports
const ReportBuilderPage = React.lazy(() => import('./pages/ReportBuilderPage').then(m => ({default: m.ReportBuilderPage})));
const ReportsListPage = React.lazy(() => import('./pages/ReportsListPage').then(m => ({default: m.ReportsListPage})));
const ReportDetailPage = React.lazy(() => import('./pages/ReportDetailPage').then(m => ({default: m.ReportDetailPage})));
const PublicVerificationPage = React.lazy(() => import('./pages/PublicVerificationPage').then(m => ({default: m.PublicVerificationPage})));

// Auth & Account
const LoginPage = React.lazy(() => import('./pages/LoginPage').then(m => ({default: m.LoginPage})));
const RegisterPage = React.lazy(() => import('./pages/RegisterPage').then(m => ({default: m.RegisterPage})));
const ForgotPasswordPage = React.lazy(() => import('./pages/ForgotPasswordPage').then(m => ({default: m.ForgotPasswordPage})));
const DashboardPage = React.lazy(() => import('./pages/DashboardPage').then(m => ({default: m.DashboardPage})));
const SavedLocationsPage = React.lazy(() => import('./pages/SavedLocationsPage').then(m => ({default: m.SavedLocationsPage})));
const SearchHistoryPage = React.lazy(() => import('./pages/SearchHistoryPage').then(m => ({default: m.SearchHistoryPage})));
const ProfilePage = React.lazy(() => import('./pages/ProfilePage').then(m => ({default: m.ProfilePage})));
const PaymentsPage = React.lazy(() => import('./pages/PaymentsPage').then(m => ({default: m.PaymentsPage})));

// Admin / Diagnostics
const AdminPage = React.lazy(() => import('./pages/AdminPage').then(m => ({default: m.AdminPage})));

// Legal & Info
const AboutPage = React.lazy(() => import('./pages/AboutPage').then(m => ({default: m.AboutPage})));
const ContactPage = React.lazy(() => import('./pages/ContactPage').then(m => ({default: m.ContactPage})));
const PrivacyPage = React.lazy(() => import('./pages/PrivacyPage').then(m => ({default: m.PrivacyPage})));
const TermsPage = React.lazy(() => import('./pages/TermsPage').then(m => ({default: m.TermsPage})));
const CookiePolicyPage = React.lazy(() => import('./pages/CookiePolicyPage').then(m => ({default: m.CookiePolicyPage})));

// Fallback
const NotFoundPage = React.lazy(() => import('./pages/NotFoundPage').then(m => ({default: m.NotFoundPage})));

export const App: React.FC = () => {
  return (
    <AuthProvider>
      <div className="min-h-screen flex flex-col bg-slate-50 font-sans text-slate-800">
        <a href="#content" className="sr-only focus:not-sr-only focus:fixed focus:z-50 focus:bg-white focus:p-4">Skip to content</a>
        <Navbar />

        <main id="content" tabIndex={-1} className="flex-1 min-w-0">
          <React.Suspense fallback={<p role="status" className="p-12 text-center">Loading page…</p>}>
          <Routes>
            {/* Core Exploration & Intelligence */}
            <Route path="/" element={<LandingPage />} />
            <Route path="/explore" element={<ExplorePage />} />
            <Route path="/compare" element={<ComparePage />} />
            <Route path="/data-sources" element={<DataSourcesPage />} />
            <Route path="/how-it-works" element={<HowItWorksPage />} />

            {/* Reports & Verification */}
            <Route path="/reports" element={<ReportsListPage />} />
            <Route path="/reports/create" element={<ReportBuilderPage />} />
            <Route path="/reports/:reportId" element={<ReportDetailPage />} />
            <Route path="/verify/:reportId" element={<PublicVerificationPage />} />

            {/* Account & Auth */}
            <Route path="/login" element={<LoginPage />} />
            <Route path="/register" element={<RegisterPage />} />
            <Route path="/forgot-password" element={<ForgotPasswordPage />} />
            <Route path="/reset-password" element={<Navigate to="/forgot-password" replace />} />
            <Route path="/dashboard" element={<DashboardPage />} />
            <Route path="/saved" element={<SavedLocationsPage />} />
            <Route path="/history" element={<SearchHistoryPage />} />
            <Route path="/profile" element={<ProfilePage />} />
            <Route path="/payments" element={<PaymentsPage />} />

            {/* Administration / System Diagnostics */}
            <Route path="/admin" element={<AdminPage />} />

            {/* Legal, Support & Transparency */}
            <Route path="/about" element={<AboutPage />} />
            <Route path="/contact" element={<ContactPage />} />
            <Route path="/privacy" element={<PrivacyPage />} />
            <Route path="/terms" element={<TermsPage />} />
            <Route path="/cookie-policy" element={<CookiePolicyPage />} />

            {/* 404 Fallback */}
            <Route path="*" element={<NotFoundPage />} />
          </Routes>
          </React.Suspense>
        </main>

        {/* Global Footer */}
        <footer className="bg-white border-t border-slate-200 mt-16 py-10">
          <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 space-y-6">
            <div className="flex flex-col md:flex-row items-start md:items-center justify-between gap-6 pb-6 border-b border-slate-100">
              <div className="flex items-center gap-3">
                <img src="/logo.png" alt="LocalLens" className="h-6 w-auto" />
                <div>
                  <span className="font-bold text-slate-800 text-sm">LocalLens</span>
                  <p className="text-xs text-slate-500">Telangana · Map data © OpenStreetMap contributors · Postal data © GeoNames.</p>
                </div>
              </div>

              <div className="flex flex-wrap gap-x-6 gap-y-2 text-xs text-slate-600">
                <Link to="/explore" className="hover:text-teal-700">Explore</Link>
                <Link to="/compare" className="hover:text-teal-700">Compare</Link>
                <Link to="/reports" className="hover:text-teal-700">Reports</Link>
                <Link to="/payments" className="hover:text-teal-700">Plans & Credits</Link>
                <Link to="/data-sources" className="hover:text-teal-700">Data Sources</Link>
                <Link to="/how-it-works" className="hover:text-teal-700">How It Works</Link>
                <Link to="/admin" className="hover:text-teal-700">Admin</Link>
              </div>
            </div>

            <div className="flex flex-col sm:flex-row items-center justify-between gap-4 text-xs text-slate-500">
              <div className="space-y-0.5 text-center sm:text-left">
                <p className="font-medium text-slate-700">Created with purpose by Maheshwaram Sree Varun</p>
                <p className="text-slate-400">© 2026 LocalLens. All rights reserved.</p>
              </div>

              <div className="flex flex-wrap justify-center items-center gap-x-4 gap-y-2 text-slate-500">
                <Link to="/about" className="hover:text-slate-600">About</Link>
                <Link to="/contact" className="hover:text-slate-600">Contact</Link>
                <Link to="/privacy" className="hover:text-slate-600">Privacy Policy</Link>
                <Link to="/terms" className="hover:text-slate-600">Terms of Service</Link>
                <Link to="/cookie-policy" className="hover:text-slate-600">Cookie Policy</Link>
              </div>
            </div>
          </div>
        </footer>
      </div>
    </AuthProvider>
  );
};

export default App;
