import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { supabase } from '../lib/supabase.js';
import { useAuth } from './AuthProvider.jsx';
import Brand from '../components/Brand.jsx';

export default function AuthPage() {
  const { configured } = useAuth();
  const navigate = useNavigate();
  const [mode, setMode] = useState('signin');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [organization, setOrganization] = useState('');
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  async function submit(event) {
    event.preventDefault(); setBusy(true); setMessage('');
    try {
      if (!configured) throw new Error('Supabase is not configured. Add VITE_SUPABASE_URL and VITE_SUPABASE_PUBLISHABLE_KEY to frontend/.env.local.');
      if (mode === 'signup') {
        const { data, error } = await supabase.auth.signUp({ email, password, options: { data: { organization_name: organization || `${email.split('@')[0]}'s workspace` }, emailRedirectTo: `${window.location.origin}/dealer` } });
        if (error) throw error;
        if (data.session) {
          navigate('/dealer', { replace: true });
          return;
        }
        setMessage('Account created. Check your email to confirm your address, then sign in.');
      } else if (mode === 'reset') {
        const { error } = await supabase.auth.resetPasswordForEmail(email, { redirectTo: `${window.location.origin}/reset-password` });
        if (error) throw error; setMessage('Password reset email sent.');
      } else {
        const { error } = await supabase.auth.signInWithPassword({ email, password });
        if (error) throw error;
        navigate('/dealer', { replace: true });
      }
    } catch (error) { setMessage(error.message || 'Authentication failed.'); } finally { setBusy(false); }
  }
  return <main className="auth-shell"><section className="auth-card"><Brand /><p className="header-kicker">ELISE AI WORKSPACE</p><h1>{mode === 'signup' ? 'Create your dealer workspace' : mode === 'reset' ? 'Reset your password' : 'Welcome back'}</h1><p className="auth-copy">Secure access for your property team.</p><form onSubmit={submit}>
    {mode === 'signup' && <label>Organization name<input value={organization} onChange={e=>setOrganization(e.target.value)} placeholder="Your realty company" /></label>}
    <label>Work email<input type="email" required autoComplete="email" value={email} onChange={e=>setEmail(e.target.value)} /></label>
    {mode !== 'reset' && <label>Password<input type="password" required minLength={8} autoComplete={mode === 'signup' ? 'new-password' : 'current-password'} value={password} onChange={e=>setPassword(e.target.value)} /></label>}
    <button className="primary-button" disabled={busy}>{busy ? 'Please wait…' : mode === 'signup' ? 'Create account' : mode === 'reset' ? 'Send reset link' : 'Sign in'}</button></form>
    {message && <p role="status" className="auth-message">{message}</p>}
    <div className="auth-links">{mode === 'signin' && <button onClick={()=>setMode('reset')}>Forgot password?</button>}<button onClick={()=>{setMode(mode==='signup'?'signin':'signup');setMessage('');}}>{mode==='signup'?'Already have an account? Sign in':'Create a workspace'}</button>{mode==='reset' && <button onClick={()=>setMode('signin')}>Back to sign in</button>}</div>
  </section></main>;
}
