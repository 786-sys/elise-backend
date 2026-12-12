# ELISE AI repair notes and provider setup

This document describes the changes in this repair package and the steps that must be completed in the hosting/provider dashboards. No live database migration or real SMS/email send was performed while preparing this package.

## Changes made in the source package

- Twilio sends the AI-generated response in the `Body` field instead of a hardcoded template label. Recipient numbers are validated as E.164 and provider errors are sanitized before they reach API clients.
- Gmail OAuth account discovery uses `users.getProfile`; `GMAIL_ACCOUNT_EMAIL` is optional and, when supplied, is checked against the authenticated mailbox. The poller no longer requires that manual field just to start.
- Gmail defaults to a broad inbox search rather than a test-only subject filter. Processed IDs are saved only after the inbound message has been handled and any enabled reply delivery succeeds. A failed delivery remains eligible for a retry when the Gmail message is polled again.
- Gmail `gmail.readonly` is the default OAuth scope. Set `GMAIL_MARK_PROCESSED_READ=true` only when you are prepared to grant `gmail.modify` and re-authorize the mailbox with `python generate_gmail_token.py`.
- Outbound delivery status, provider message IDs, errors and attempts are persisted. Repeated provider events can retry the previously stored response rather than silently dropping it as a duplicate.
- External message sending defaults to `AUTO_SEND_MESSAGES=false`. Turn it on only after provider account/sender configuration, consent and a real test recipient have been checked.
- Twilio webhooks require signature validation. In production the signature is checked against the configured `PUBLIC_BASE_URL` plus the webhook path.
- Brevo inbound requests use a long random `INBOUND_WEBHOOK_TOKEN` in the webhook URL path. The generic email inbound endpoint uses a bearer token.
- Inbound provider messages are routed through `organization_channel_endpoints`; missing mappings return an error rather than falling back to the demo tenant.
- Organization membership selection is explicit when a user belongs to multiple businesses. The selected ID is sent in `X-Organization-ID`.
- CORS is configurable; production requires explicit HTTPS frontend origins, Supabase Auth configuration, and a PostgreSQL database.
- Demo seed data is opt-in and local-only. `.env`, local databases, virtual environments, dependencies, and recordings are not included in the repair ZIP.

## Twilio

Set these backend environment variables on the hosting provider:

```env
TWILIO_ACCOUNT_SID=your_account_sid
TWILIO_AUTH_TOKEN=your_auth_token
TWILIO_PHONE_NUMBER=+91XXXXXXXXXX
PUBLIC_BASE_URL=https://your-backend-domain.example
AUTO_SEND_MESSAGES=false
```

Configure the Twilio phone number's incoming-message webhook as:

`https://your-backend-domain.example/api/v1/webhooks/twilio/sms`

Use HTTP POST. The backend validates `X-Twilio-Signature` against the configured public URL and the submitted form fields. The URL used in Twilio Console must exactly match the externally visible URL, including any path prefix if your hosting platform uses one. Do not test with an unsigned manual request; it should be rejected.

After the destination mapping is inserted in Supabase, send a test SMS from a phone you control. Confirm the inbound event, organization, reply text, provider response and delivery status in server logs/database before enabling customer traffic. The Twilio account must be capable of sending to the destination and any trial-account restrictions must be satisfied.

## Brevo

Set:

```env
EMAIL_PROVIDER=brevo
EMAIL_PROVIDER_API_KEY=your_brevo_api_key
EMAIL_FROM=verified-sender@example.com
INBOUND_WEBHOOK_TOKEN=generate-a-long-random-secret-at-least-32-characters
INBOUND_EMAIL_PROVIDER=brevo
AUTO_SEND_MESSAGES=false
```

Verify the sender/domain in the Brevo account. The outbound adapter uses `POST https://api.brevo.com/v3/smtp/email` with the `api-key` header. A syntactically plausible API key or sender address does not prove that the account accepts the request.

Configure the Brevo inbound webhook URL as:

`https://your-backend-domain.example/api/v1/webhooks/brevo/inbound/YOUR_LONG_RANDOM_SECRET`

The secret is part of the URL. Treat it like a password: keep it in the hosting environment and Brevo webhook configuration, never in frontend code, screenshots or source control. Add a `brevo/email` endpoint mapping for each receiving address in `To`/`Recipients`.

## Gmail

Set:

```env
INBOUND_EMAIL_PROVIDER=gmail
GMAIL_CLIENT_ID=your_oauth_client_id
GMAIL_CLIENT_SECRET=your_oauth_client_secret
GMAIL_REFRESH_TOKEN=your_refresh_token
GMAIL_ACCOUNT_EMAIL=inbox@example.com
GMAIL_SEARCH_QUERY=in:inbox newer_than:30d -from:me
GMAIL_MARK_PROCESSED_READ=false
```

`GMAIL_ACCOUNT_EMAIL` is optional because the poller obtains the signed-in mailbox from Gmail, but filling it in adds an account-mismatch check and makes the intended mapping explicit. Insert a `gmail/email` entry using the mailbox address. This version runs one Gmail mailbox poller per backend deployment.

To mark messages as read, set `GMAIL_MARK_PROCESSED_READ=true` and re-run the OAuth token generator so the refresh token is granted `https://www.googleapis.com/auth/gmail.modify`. The read-only grant cannot modify message labels. See [Gmail API scope documentation](https://developers.google.com/workspace/gmail/api/auth/scopes).

## Organization routing and multi-tenant behavior

For SMS, the `To` number identifies the tenant. For Brevo inbound email, the actual recipient address identifies the tenant. For Gmail, the authenticated mailbox profile address identifies the tenant. A missing or inactive mapping is rejected; there is no `legacy-elise` or demo-workspace fallback.

Current provider credentials are configured once per backend deployment. The receiving-destination mapping provides inbound routing; it does not yet manage per-organization Twilio accounts, Brevo API keys, sender identities, or multiple Gmail OAuth connections.

## Rate limiting

The public customer portal remains accessible without a customer login. The backend has a small per-process IP throttle for public text/voice ingestion. It is not a distributed rate limiter and cannot replace a CDN/WAF, CAPTCHA, bot protection, request-size limits, and alerting. Since a public enquiry can cause an automated reply when `AUTO_SEND_MESSAGES=true`, verify email/phone ownership or use a CAPTCHA/abuse-control flow before enabling public outbound replies. Configure edge protection for the production frontend/API before opening the portal to general traffic.

## Verification performed while preparing this package

- Python syntax compilation: passed.
- Backend unit tests: 27 passed.
- FastAPI application import and route registration: passed in local SQLite mode.
- Twilio live send: not performed.
- Brevo API authentication/sender verification: not performed.
- Gmail OAuth refresh and inbox poll: not performed.
- Supabase migrations 0004/0005: not executed against the live project.
- Frontend production build: not verified because npm dependencies were not available in the local offline package cache. A workspace-key remount was added so switching organizations reloads page data, but the JSX still needs a Vite build check.

A green local test suite does not prove production provider credentials, callback URL configuration, sender verification, or Supabase RLS behavior. Complete the provider-specific tests above before setting `AUTO_SEND_MESSAGES=true`.
