# ELISE AI Frontend

React + Vite customer portal and property-dealer CRM workspace.

## Run locally

1. Start the FastAPI backend from the project root:

   ```bat
   .venv\Scripts\activate
   uvicorn app.main:app --reload
   ```

2. In a second terminal, enter the frontend folder and install dependencies:

   ```bat
   cd frontend
   npm install
   npm run dev
   ```

3. Open `http://127.0.0.1:5173` for the ELISE-branded customer landing page.
4. Open `http://127.0.0.1:5173/dealer` for the dealer workspace.

Vite proxies `/api/*` and `/health` to `http://127.0.0.1:8000` in development. Set `VITE_API_ROOT` only when using a separately hosted API.

## Customer portal

The landing page presents three ways to contact the organization's assistant:

- SMS: sends the enquiry through `POST /api/v1/channels/sms/inbound`.
- Email: sends the enquiry through `POST /api/v1/channels/email/inbound`.
- Voice: records or uploads audio, sends it to `POST /api/v1/channels/voice/transcribe`, then submits the transcript to `POST /api/v1/channels/voice/transcript` and plays any returned TTS audio.

The browser remembers the returned customer and conversation IDs so that subsequent enquiries from the same browser can continue the existing conversation. A customer must use the same phone/email or an already linked contact method for cross-channel identity to resolve reliably.

## Dealer workspace

The dealer console uses the existing CRM APIs for dashboard KPIs, leads, properties, tasks, appointments, conversations, knowledge uploads and integration status. A conversation-list endpoint was added at `GET /api/v1/crm/conversations` for the AI Inbox.

## Important multi-organization limitation

The dealer workspace selector loads the signed-in user’s active organization memberships from `GET /api/v1/organizations` and sends the selected organization ID in `X-Organization-ID`. This UI switcher relies on the Supabase migrations and RLS policies described in the root `AUTH_SETUP.md`; it is not a substitute for applying and testing those migrations in the target project. The public customer portal remains public and should be protected with CDN/WAF rate limits and bot controls before launch.

## Channel limitations

- SMS requires a configured Twilio number and provider setup for actual outbound delivery. With outbound sending disabled, the API returns a locally generated response for demonstration.
- Email requires Gmail/Brevo provider setup for external inbound/outbound delivery. The browser email form submits to the backend's inbound email processing route.
- Voice in this UI is browser microphone/file capture, not a live Twilio phone call. Live phone calls require a separate incoming-call webhook and Twilio Voice/Media Streams integration.
