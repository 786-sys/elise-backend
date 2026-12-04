import { Navigate, Route, Routes } from 'react-router-dom';
import CustomerPortal from './pages/CustomerPortal.jsx';
import DealerApp from './pages/DealerApp.jsx';
import AuthPage from './auth/AuthPage.jsx';
import ResetPasswordPage from './auth/ResetPasswordPage.jsx';
import { useAuth } from './auth/AuthProvider.jsx';
function DealerGate() { const { user, loading, configured } = useAuth(); if (loading) return <div className="auth-loading">Loading secure workspace…</div>; if (!configured || !user) return <Navigate to="/login" replace />; return <DealerApp />; }
export default function App() { return <Routes><Route path="/" element={<CustomerPortal />} /><Route path="/login" element={<AuthPage />} /><Route path="/reset-password" element={<ResetPasswordPage />} /><Route path="/dealer/*" element={<DealerGate />} /><Route path="*" element={<Navigate to="/" replace />} /></Routes>; }
