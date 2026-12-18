"""
Telegram Mute O'Clock: hide Telegram folders and their chats on a schedule.

Settings live in config.json (edit it by hand or with the page in docs/index.html).

Modes (python muteoclock.py <mode>):
  auto   - show or hide, depending on the time (the schedule uses this)
  hide   - hide the scheduled folders now
  show   - bring the scheduled folders back now
  list   - save your folder and chat names to state/chats.json (for the settings page)
  plan   - print what "setup" would do, change nothing
  setup  - one-time clean-up, see README
"""

import asyncio
import base64
import json
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from telethon import TelegramClient, utils
from telethon.extensions import BinaryReader
from telethon.sessions import StringSession
from telethon.tl.functions.account import (
    GetReactionsNotifySettingsRequest, SetReactionsNotifySettingsRequest, UpdateNotifySettingsRequest)
from telethon.tl.functions.messages import (
    GetDialogFiltersRequest, UpdateDialogFilterRequest, UpdateDialogFiltersOrderRequest)
from telethon.tl.types import (
    DialogFilter, InputNotifyPeer, InputPeerNotifySettings, ReactionNotificationsFromAll,
    ReactionNotificationsFromContacts, ReactionsNotifySettings)

ROOT = Path(__file__).parent
STATE = ROOT / "state"
HIDDEN_FILE = STATE / "hidden_folders.json"
BACKUP_FILE = STATE / "backup_all_folders.json"
CHATS_FILE = STATE / "chats.json"

CONFIG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))


def norm(s):
    return " ".join((s or "").split()).lower()


def names(key):
    return [norm(x) for x in CONFIG.get(key, []) if norm(x)]


TZ = ZoneInfo(CONFIG.get("timezone", "UTC"))
VISIBLE_FROM = int(CONFIG.get("visible_from", 16))
VISIBLE_UNTIL = int(CONFIG.get("visible_until", 22))
ALWAYS_FOLDERS = names("always_visible_folders")
SCHEDULED_FOLDERS = names("scheduled_folders")
# Folders marked "Other": left alone. With new_folders_follow_schedule, every folder that is not
# Always or Other is hidden on the schedule, so new folders follow the rules by themselves.
OTHER_FOLDERS = names("other_folders")
FOLLOW_NEW = bool(CONFIG.get("new_folders_follow_schedule", False))
ALWAYS_CHATS = names("always_visible_chats")
DELETE_OTHER_FOLDERS = bool(CONFIG.get("delete_other_folders", False))
ARCHIVE_EVERYTHING_ELSE = bool(CONFIG.get("archive_everything_else", False))
MUTE_HIDDEN = bool(CONFIG.get("mute_hidden_chats", False))
MUTE_ARCHIVED = bool(CONFIG.get("mute_archived_chats", False))
# Notifications about reactions to your messages ignore chat muting. "keep", "contacts" or "off".
REACTIONS = str(CONFIG.get("reaction_notifications", "keep")).lower()

# "Mute until" values used as markers, so "show" can restore what "hide" muted.
MARK_WAS_UNMUTED = 2147480001
MARK_WAS_MUTED = 2147480002
MARKS = {MARK_WAS_UNMUTED, MARK_WAS_MUTED}
MUTE_FOREVER = 2147483647


# ---------------- helpers ----------------

def visible_now():
    h = datetime.now(TZ).hour
    if VISIBLE_FROM <= VISIBLE_UNTIL:
        return VISIBLE_FROM <= h < VISIBLE_UNTIL
    return h >= VISIBLE_FROM or h < VISIBLE_UNTIL  # window over midnight, e.g. 20 -> 2


def title(f):
    t = f.title
    return (t if isinstance(t, str) else getattr(t, "text", "")) or ""


def matches(f, wanted):
    return norm(title(f)) in wanted


def is_scheduled(f):
    if matches(f, SCHEDULED_FOLDERS):
        return True
    return FOLLOW_NEW and not matches(f, ALWAYS_FOLDERS) and not matches(f, OTHER_FOLDERS)


def dump(f):
    return base64.b64encode(bytes(f)).decode()


def load(s):
    return BinaryReader(base64.b64decode(s)).tgread_object()


def is_person(d):
    return d.is_user and not getattr(d.entity, "bot", False)


def is_always_chat(d):
    name = norm(d.name)
    return any(t in name for t in ALWAYS_CHATS)


def is_always(d):
    return is_person(d) or is_always_chat(d)


def kind(d):
    if getattr(d.entity, "bot", False):
        return "bot"
    if d.is_user:
        return "person"
    if d.is_channel and not d.is_group:
        return "channel"
    return "group"


def in_folder(d, f):
    ids = lambda peers: {utils.get_peer_id(p) for p in (peers or [])}
    if d.id in ids(f.exclude_peers):
        return False
    if d.id in ids(f.include_peers) | ids(f.pinned_peers):
        return True
    k = kind(d)
    if k == "bot":
        return bool(f.bots)
    if k == "person":
        return bool(f.contacts if getattr(d.entity, "contact", False) else f.non_contacts)
    if k == "channel":
        return bool(f.broadcasts)
    return bool(f.groups)


def mute_value(d):
    s = d.dialog.notify_settings
    v = getattr(s, "mute_until", None) if s else None
    if hasattr(v, "timestamp"):
        v = int(v.timestamp())
    return v or 0


def is_muted(d):
    return mute_value(d) > time.time()


async def apply_reactions(client):
    """Set who may notify you about reactions to your messages, if the setting asks for it."""
    want = {"off": None, "contacts": ReactionNotificationsFromContacts(),
            "everyone": ReactionNotificationsFromAll()}
    if REACTIONS not in want:
        return
    cur = await client(GetReactionsNotifySettingsRequest())
    if type(cur.messages_notify_from) is type(want[REACTIONS]):
        return
    await client(SetReactionsNotifySettingsRequest(ReactionsNotifySettings(
        sound=cur.sound, show_previews=cur.show_previews,
        messages_notify_from=want[REACTIONS], stories_notify_from=cur.stories_notify_from,
        poll_votes_notify_from=getattr(cur, "poll_votes_notify_from", None))))
    print(f"Reaction notifications for messages: {REACTIONS}.")


async def set_mute(client, d, until):
    await client(UpdateNotifySettingsRequest(
        peer=InputNotifyPeer(d.input_entity),
        settings=InputPeerNotifySettings(mute_until=until)))
    await asyncio.sleep(0.3)


async def move(client, dialogs, folder_id):
    """folder_id 1 = archive, 0 = main list."""
    ents = [d.entity for d in dialogs]
    for i in range(0, len(ents), 50):
        await client.edit_folder(ents[i:i + 50], folder_id)
        await asyncio.sleep(1)


async def get_folders(client):
    res = await client(GetDialogFiltersRequest())
    return [f for f in getattr(res, "filters", res) if isinstance(f, DialogFilter)]


def git_save(message):
    """Commit and push state/. Returns False if that failed."""
    if not os.environ.get("GITHUB_ACTIONS"):
        return True  # local run: the files on disk are enough
    steps = [
        ["git", "config", "user.name", "muteoclock"],
        ["git", "config", "user.email", "muteoclock@users.noreply.github.com"],
        ["git", "add", "-A", "state"],
        ["git", "commit", "-m", message],
        ["git", "pull", "--rebase"],
        ["git", "push"],
    ]
    for c in steps:
        r = subprocess.run(c, capture_output=True, text=True)
        if r.returncode != 0 and not (c[1] == "commit" and "nothing to commit" in r.stdout):
            print("git failed:", " ".join(c), r.stderr.strip())
            return False
    return True


# ---------------- modes ----------------

async def list_chats(client):
    folders = await get_folders(client)
    chats = []
    async for d in client.iter_dialogs():
        if is_person(d):
            continue
        chats.append({
            "name": d.name or "",
            "type": kind(d),
            "folders": [title(f) for f in folders if in_folder(d, f)],
            "archived": d.folder_id == 1,
        })
    hidden = []
    if HIDDEN_FILE.exists():
        hidden = [title(load(s)) for s in json.loads(HIDDEN_FILE.read_text())["folders"]]
    STATE.mkdir(exist_ok=True)
    CHATS_FILE.write_text(json.dumps({
        "updated": datetime.now(TZ).isoformat(timespec="minutes"),
        "folders": [title(f) for f in folders] + [h for h in hidden if h not in map(title, folders)],
        "chats": chats,
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Saved {len(folders)} folders and {len(chats)} groups/channels/bots to state/chats.json")
    git_save("Update chat list")


async def setup(client, apply):
    folders = await get_folders(client)
    keep = [f for f in folders if matches(f, ALWAYS_FOLDERS) or is_scheduled(f)]
    delete = [f for f in folders if f not in keep] if DELETE_OTHER_FOLDERS else []
    print("Folders now:     " + ", ".join(title(f) for f in folders))
    print("Folders kept:    " + (", ".join(title(f) for f in keep) or "none"))
    print("Folders deleted: " + (", ".join(title(f) for f in delete) or "none"))
    missing = [n for n in ALWAYS_FOLDERS + SCHEDULED_FOLDERS
               if n not in [norm(title(f)) for f in folders]]
    if missing and not HIDDEN_FILE.exists():
        print("!! Folders in config.json that were not found: " + ", ".join(missing))

    to_archive, back, to_mute = [], [], []
    async for d in client.iter_dialogs():
        if is_always_chat(d):
            print(f"Always visible: {d.name}")
            if d.folder_id == 1:
                back.append(d)
            continue
        if is_person(d) or any(in_folder(d, f) for f in keep):
            continue
        will_be_archived = d.folder_id == 1
        if ARCHIVE_EVERYTHING_ELSE and d.folder_id != 1:
            to_archive.append(d)
            will_be_archived = True
        if MUTE_ARCHIVED and will_be_archived and not is_muted(d):
            to_mute.append(d)

    print(f"\nTo archive: {len(to_archive)}")
    for d in to_archive:
        print("  " + d.name)
    print(f"To bring back from the archive: {len(back)}")
    print(f"To mute: {len(to_mute)}" + ("  (slow: Telegram allows ~100 per 15 min)" if to_mute else ""))

    if not apply:
        print("\nPlan only, nothing changed.")
        return

    STATE.mkdir(exist_ok=True)
    if not BACKUP_FILE.exists():
        BACKUP_FILE.write_text(json.dumps(
            {"saved": datetime.now(TZ).isoformat(), "folders": [dump(f) for f in folders]}))
        if not git_save("Back up all folders"):
            sys.exit("Could not save the folder backup, nothing changed.")

    for f in delete:
        await client(UpdateDialogFilterRequest(id=f.id))
        await asyncio.sleep(1)
    await move(client, to_archive, 1)
    await move(client, back, 0)
    for n, d in enumerate(to_mute, 1):
        await set_mute(client, d, MUTE_FOREVER)
        if n % 25 == 0:
            print(f"  muted {n}/{len(to_mute)}")
    print(f"Done: deleted {len(delete)} folders, archived {len(to_archive)}, muted {len(to_mute)}.")


async def hide(client):
    folders = await get_folders(client)
    sched = [f for f in folders if is_scheduled(f)]
    always = [f for f in folders if matches(f, ALWAYS_FOLDERS)]

    if not sched:
        # Already hidden: put back into the archive any hidden chat that came out.
        if HIDDEN_FILE.exists():
            ids = set(json.loads(HIDDEN_FILE.read_text()).get("chat_ids", []))
            back = [d async for d in client.iter_dialogs(folder=0)
                    if d.id in ids and not is_always(d)]
            await move(client, back, 1)
            print(f"Already hidden; re-archived {len(back)} chats.")
            for d in back:
                print(f"  came back: {d.name} (muted: {is_muted(d)})")
        else:
            print("Nothing to hide (no scheduled folder found).")
        return

    hide_list = []
    async for d in client.iter_dialogs(folder=0):
        if is_always(d) or any(in_folder(d, f) for f in always):
            continue
        if any(in_folder(d, f) for f in sched):
            hide_list.append(d)

    # Save the folders and chat list first; change nothing until that is stored.
    # If some folders are already hidden, keep their saved copies too.
    STATE.mkdir(exist_ok=True)
    old = json.loads(HIDDEN_FILE.read_text()) if HIDDEN_FILE.exists() else {}
    keep = [s for s in old.get("folders", []) if load(s).id not in {f.id for f in sched}]
    HIDDEN_FILE.write_text(json.dumps({
        "order": old.get("order") or [f.id for f in folders],
        "folders": keep + [dump(f) for f in sched],
        "chat_ids": sorted(set(old.get("chat_ids", [])) | {d.id for d in hide_list}),
    }))
    if not git_save("Hide scheduled folders"):
        sys.exit("Could not save the folders, nothing hidden.")

    await move(client, hide_list, 1)
    for f in sched:
        await client(UpdateDialogFilterRequest(id=f.id))
        await asyncio.sleep(1)
    if MUTE_HIDDEN:
        for d in hide_list:
            if mute_value(d) not in MARKS:
                await set_mute(client, d, MARK_WAS_MUTED if is_muted(d) else MARK_WAS_UNMUTED)
    print(f"Hidden: {', '.join(title(f) for f in sched)}; archived {len(hide_list)} chats"
          + (", muted them" if MUTE_HIDDEN else "") + ".")


async def show(client):
    if HIDDEN_FILE.exists():
        saved = json.loads(HIDDEN_FILE.read_text())
        sched = [load(s) for s in saved["folders"]]
        current = [f.id for f in await get_folders(client)]
        for f in sched:
            if f.id not in current:
                await client(UpdateDialogFilterRequest(id=f.id, filter=f))
                await asyncio.sleep(1)
        current = [f.id for f in await get_folders(client)]
        order = [i for i in saved["order"] if i in current] + \
                [i for i in current if i not in saved["order"]]
        await client(UpdateDialogFiltersOrderRequest(order=order))
        print("Restored folders: " + ", ".join(title(f) for f in sched))

        # Only the chats "hide" archived come back; chats you archived yourself stay archived.
        if "chat_ids" in saved:
            ids = set(saved["chat_ids"])
            back = [d async for d in client.iter_dialogs(folder=1) if d.id in ids]
        else:  # state saved by an older version without the chat list
            back = [d async for d in client.iter_dialogs(folder=1) if any(in_folder(d, f) for f in sched)]
        await move(client, back, 0)
        print(f"Unarchived {len(back)} chats.")
        HIDDEN_FILE.unlink()
        git_save("Show scheduled folders")
    else:
        print("Nothing hidden.")

    # Undo mutes done by "hide" (also if mute_hidden_chats was switched off meanwhile).
    marked = [d async for d in client.iter_dialogs() if mute_value(d) in MARKS]
    for d in marked:
        await set_mute(client, d, 0 if mute_value(d) == MARK_WAS_UNMUTED else MUTE_FOREVER)
    if marked:
        print(f"Restored notifications of {len(marked)} chats.")


async def main():
    mode = (sys.argv[1] if len(sys.argv) > 1 else "auto").lower()
    if mode == "auto":
        if CONFIG.get("paused"):
            print("Paused: nothing changes until you resume (\"paused\" in config.json).")
            return
        mode = "show" if visible_now() else "hide"
    print(f"Mode: {mode} ({datetime.now(TZ):%H:%M} {TZ.key}, "
          f"visible {VISIBLE_FROM:02d}:00-{VISIBLE_UNTIL:02d}:00)")

    api_id = os.environ.get("TG_API_ID", "").strip()
    if not api_id.isdigit():
        sys.exit("TG_API_ID must be the number from my.telegram.org (value not shown).")
    client = TelegramClient(StringSession(os.environ["TG_SESSION"].strip()),
                            int(api_id), os.environ["TG_API_HASH"].strip(),
                            flood_sleep_threshold=3600)
    async with client:
        if mode in ("hide", "show", "setup"):
            await apply_reactions(client)
        if mode in ("hide", "show"):
            # Always-visible chats must never sit in the archive.
            stray = [d async for d in client.iter_dialogs(folder=1) if is_always_chat(d)]
            if stray:
                await move(client, stray, 0)
                print("Brought back from the archive: " + ", ".join(d.name for d in stray))
        if mode == "list":
            await list_chats(client)
        elif mode in ("plan", "setup"):
            await setup(client, apply=(mode == "setup"))
        elif mode == "hide":
            await hide(client)
        elif mode == "show":
            await show(client)
        else:
            sys.exit(f"Unknown mode: {mode}")


if __name__ == "__main__":
    asyncio.run(main())
