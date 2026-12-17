"""Run once on your own computer to get the session string. Never share the output."""

from telethon.sync import TelegramClient
from telethon.sessions import StringSession

api_id = int(input("API ID: ").strip())
api_hash = input("API hash: ").strip()

with TelegramClient(StringSession(), api_id, api_hash) as client:
    print("\nYour session string (put it in the GitHub secret TG_SESSION, nowhere else):\n")
    print(client.session.save())
