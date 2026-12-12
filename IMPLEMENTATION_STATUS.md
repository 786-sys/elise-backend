# ELISE AI implementation and repair status

## Existing application retained

- React customer portal and dealer UI.
- FastAPI API, Supabase Auth integration, LangGraph workflow, CRM services and local SQLite demo mode.
- Twilio, Brevo, Gmail, Deepgram and Edge TTS provider adapters.

## Repairs included in this package

- Twilio sends the actual generated SMS body.
- Gmail mailbox account is read from the authenticated profile when not manually configured; Gmail mark-as-read uses an explicitly opt-in modify scope.
- Outbound messages persist delivery status and provider metadata; duplicate inbound events can retry a previously failed response.
- Public/provider inbound paths require explicit tenant selection/routing and no longer silently route unmatched provider destinations to the demo tenant.
- Organization membership selection supports the frontend workspace selector and `X-Organization-ID` request header.
- Selected database uniqueness boundaries now include organization IDs in migration 0005.
- Production startup checks enforce Supabase PostgreSQL, Supabase Auth settings, explicit HTTPS CORS origins, and required provider webhook settings where applicable.
- Demo seeding and external delivery are opt-in; secrets and local runtime artifacts are excluded from the repair archive.
- PostgreSQL qmark translation avoids replacing placeholder-like characters inside literals and comments.

## Verification

See `VERIFICATION_STATUS.md` for exact checks performed and items requiring the user's own provider/Supabase accounts.
