import { createClient, navigatorLock } from '@supabase/supabase-js';

const url = import.meta.env.VITE_SUPABASE_URL;
const key = import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY;

// Supabase's background refresh tick can request a 0ms lock. When a sign-in,
// getSession or token refresh already owns the lock, the old SDK rejects
// immediately. Queue that tick briefly instead of surfacing an unhandled
// NavigatorLockAcquireTimeoutError to the browser.
const authLock = (name, acquireTimeout, fn) =>
  navigatorLock(name, acquireTimeout === 0 ? 5000 : acquireTimeout, fn);

export const supabase = url && key
  ? createClient(url, key, {
      auth: {
        persistSession: true,
        autoRefreshToken: true,
        detectSessionInUrl: true,
        lock: authLock,
      },
    })
  : null;

// Keep a single in-memory session snapshot for the whole SPA. AuthProvider and
// API requests read the same snapshot; they do not independently call
// getSession() and compete for the auth lock.
let currentSession = null;
let sessionInitialized = !supabase;
const authStateListeners = new Set();

if (supabase) {
  supabase.auth.onAuthStateChange((event, session) => {
    currentSession = session ?? null;
    if (event === 'INITIAL_SESSION') sessionInitialized = true;

    for (const listener of authStateListeners) {
      listener(currentSession, event);
    }
  });
}

export function getCurrentSession() {
  return currentSession;
}

export function subscribeToAuthState(listener) {
  authStateListeners.add(listener);

  // The INITIAL_SESSION event can arrive before React effects subscribe.
  if (sessionInitialized) listener(currentSession, 'INITIAL_SESSION');

  return () => authStateListeners.delete(listener);
}
