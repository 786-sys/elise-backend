
import json
from pathlib import Path

from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

BASE_DIR = Path(__file__).resolve().parent
CREDENTIALS_FILE = BASE_DIR / "credentials.json"
ENV_FILE = BASE_DIR / ".env"

def get_scopes() -> list[str]:
    # gmail.modify includes read access and is needed only when marking handled
    # messages as read. Otherwise request the narrower read-only permission.
    from dotenv import dotenv_values
    settings = dotenv_values(ENV_FILE) if ENV_FILE.exists() else {}
    mark_read = str(settings.get("GMAIL_MARK_PROCESSED_READ", "false")).strip().lower() in {"1", "true", "yes", "on"}
    scope = "https://www.googleapis.com/auth/gmail.modify" if mark_read else "https://www.googleapis.com/auth/gmail.readonly"
    return [scope]


def update_env(updates):
    lines = ENV_FILE.read_text(encoding="utf-8").splitlines()
    updated_keys = set()
    new_lines = []

    for line in lines:
        stripped = line.strip()

        if not stripped or stripped.startswith("#") or "=" not in line:
            new_lines.append(line)
            continue

        key = line.split("=", 1)[0].strip()

        if key in updates:
            new_lines.append(f"{key}={updates[key]}")
            updated_keys.add(key)
        else:
            new_lines.append(line)

    for key, value in updates.items():
        if key not in updated_keys:
            new_lines.append(f"{key}={value}")

    ENV_FILE.write_text(
        "\n".join(new_lines) + "\n",
        encoding="utf-8"
    )


def main():
    if not CREDENTIALS_FILE.exists():
        raise FileNotFoundError(
            "credentials.json is missing from the backend root."
        )

    if not ENV_FILE.exists():
        raise FileNotFoundError(".env file was not found.")

    client_data = json.loads(
        CREDENTIALS_FILE.read_text(encoding="utf-8")
    )

    client_type = (
        "installed" if "installed" in client_data else "web"
    )

    client_info = client_data[client_type]

    print("Starting Gmail OAuth authentication...")
    print("A browser window will open.")

    flow = InstalledAppFlow.from_client_secrets_file(
        str(CREDENTIALS_FILE),
        get_scopes()
    )

    credentials = flow.run_local_server(
        port=0,
        access_type="offline",
        prompt="consent"
    )

    if not credentials.refresh_token:
        raise RuntimeError(
            "No refresh token received. Check OAuth consent "
            "and try authorizing again."
        )

    # Verify access by retrieving the Gmail profile.
    gmail = build(
        "gmail",
        "v1",
        credentials=credentials
    )

    profile = gmail.users().getProfile(
        userId="me"
    ).execute()

    gmail_address = profile["emailAddress"]

    updates = {
        "GMAIL_CLIENT_ID": client_info["client_id"],
        "GMAIL_CLIENT_SECRET": client_info["client_secret"],
        "GMAIL_REFRESH_TOKEN": credentials.refresh_token,
        "GMAIL_ACCOUNT_EMAIL": gmail_address,
        "GMAIL_MARK_PROCESSED_READ": "false"
    }

    update_env(updates)

    print("\nGmail authentication successful!")
    print(f"Connected Gmail account: {gmail_address}")
    print("OAuth credentials saved into .env.")
    if "https://www.googleapis.com/auth/gmail.modify" in get_scopes():
        print("The token includes gmail.modify so ELISE can mark handled messages as read.")
    print("No credentials have been printed.")


if __name__ == "__main__":
    main()
