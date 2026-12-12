import asyncio
from app.integrations.providers import TwilioProvider

async def main():
    twilio = TwilioProvider()

    if not twilio.configured:
        print("Twilio configuration is incomplete")
        return

    recipient = input("Enter your verified mobile number (+91...): ")

    try:
        result = await twilio.send_sms(
            recipient.strip(),
            "sms_appointment_reminders"
        )

        print("\nSMS REQUEST SUCCESSFUL")
        print("Message SID:", result.get("sid"))
        print("Status:", result.get("status"))
        print("From:", result.get("from"))
        print("To:", result.get("to"))

    except Exception as error:
        print("\nSMS FAILED")
        print(type(error).__name__, str(error))

if __name__ == "__main__":
    asyncio.run(main())