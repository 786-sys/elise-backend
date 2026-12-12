import asyncio
import httpx
from app.config import get_settings


async def main():
    settings = get_settings()

    api_key = (settings.email_provider_api_key or "").strip()
    sender = (settings.email_from or "").strip()

    if not api_key or not sender:
        print("ERROR: Brevo API key or sender email missing.")
        return

    recipient = input("Enter your test recipient email: ").strip()

    if not recipient:
        print("Recipient is required.")
        return

    payload = {
        "sender": {
            "name": "ELISE AI",
            "email": sender
        },
        "to": [{"email": recipient}],
        "subject": "ELISE AI - Outbound Email Test",
        "textContent": (
            "Hello! This is a test email from ELISE AI. "
            "Brevo outbound email integration is being verified."
        )
    }

    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.post(
            "https://api.brevo.com/v3/smtp/email",
            headers={
                "api-key": api_key,
                "accept": "application/json",
                "content-type": "application/json"
            },
            json=payload
        )

    print("HTTP Status:", response.status_code)

    try:
        result = response.json()
    except ValueError:
        result = {}

    if response.status_code == 201:
        print("SUCCESS: Email accepted by Brevo!")
        print("Message ID:", result.get("messageId"))
    else:
        print("FAILED:", result.get("code"))
        print("Details:", result.get("message"))


if __name__ == "__main__":
    asyncio.run(main())
    