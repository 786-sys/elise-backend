import httpx
from app.config import get_settings

settings = get_settings()

api_key = (settings.email_provider_api_key or "").strip()

if not api_key:
    raise SystemExit("ERROR: EMAIL_PROVIDER_API_KEY is missing")

response = httpx.get(
    "https://api.brevo.com/v3/account",
    headers={
        "api-key": api_key,
        "accept": "application/json"
    },
    timeout=20
)

print("Brevo HTTP status:", response.status_code)

if response.status_code == 200:
    print("SUCCESS: Brevo API authentication working!")
else:
    try:
        data = response.json()
        print("Provider error:", data.get("code"))
        print("Message:", data.get("message"))
    except ValueError:
        print("Brevo returned an unexpected response.")