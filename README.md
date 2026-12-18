# Telegram Mute O'Clock

Hide Telegram folders, and the chats in them, on a schedule. For example: your group chats and channels show up only from 16:00 to 22:00. The rest of the day Telegram shows only people and the few chats you choose.

It works on every device at once (phone, desktop, web), because it changes your Telegram account, not one app. It runs for free on GitHub Actions, so nothing needs to stay on.

- **Scheduled folders** disappear outside your hours, and their chats move to the archive. When the hours start, the folders come back exactly as they were, and their chats come out of the archive.
- **Always-visible folders and chats** are never touched. Chats with people are always visible.
- A **settings page** (`docs/index.html`) lets you pick folders, chats and hours from any browser, phone included.

> Telegram has no setting for this. Mute O'Clock uses Telegram's official API on your behalf, with your own login. Use it at your own risk.

## How it works

Twice a day, when your hours begin and when they end, a free timer (cron-job.org, see step 7) starts a GitHub Action that runs `muteoclock.py`. It checks the time in your time zone:

- **Outside your hours:** it saves the scheduled folders to `state/hidden_folders.json`, moves their chats to the archive, then deletes the folders.
- **Inside your hours:** it recreates the folders from that file, in the same order, and takes their chats out of the archive.

Nothing is ever deleted except folder *definitions*, and those are saved first. Chats and messages are never deleted.

## Setup (about 20 minutes)

**Easiest: follow the guide at https://muteoclock.pterodactyl.supplies/** (the setup guide). It walks you through every step below, works on a phone, and never sees your Telegram keys or login.

You need a free GitHub account and your phone for the Telegram login code. A computer is optional (see step 3).

### 1. Make your own private copy

Press **Use this template → Create a new repository** and choose **Private**.

It has to be private: it will hold your folder backups and chat names in `state/`.

### 2. Get Telegram API keys

1. Log in at [my.telegram.org](https://my.telegram.org) → **API development tools**.
2. Create an app with any title and short name. For platform choose **Other** and describe it, e.g. "Personal script that archives my folders on a schedule".
3. Keep the page open. You need **App api_id** and **App api_hash**.

### 3. Log in once

**With a computer** (Python 3 installed):

```
pip install telethon
curl -O https://raw.githubusercontent.com/pterodactylsupplies/muteoclock/main/login.py
python login.py
```

**With only a phone:** open your copy on GitHub → **Code → Codespaces → Create codespace on main** (or open `https://codespaces.new/yourname/your-repo`). It's a free small computer in the browser, already set up with Telethon. When the terminal appears at the bottom, type `python login.py`. Delete the codespace afterwards at [github.com/codespaces](https://github.com/codespaces).

Either way, enter the API ID, API hash, your phone number and the code Telegram sends you. It prints a long **session string**.

**The session string is a full login to your Telegram account.** Paste it only into the GitHub secret below, nowhere else. You can end it anytime in Telegram → Settings → Devices.

### 4. Add three secrets

In your repository: **Settings → Secrets and variables → Actions → New repository secret**:

| Name | Value |
|---|---|
| `TG_API_ID` | the number from my.telegram.org |
| `TG_API_HASH` | the 32-character code from my.telegram.org |
| `TG_SESSION` | the session string from `login.py` |

Copy each value right before you paste it. A common mistake is pasting the session string twice.

### 5. Choose your settings

Open the settings page (see below), or edit `config.json` directly:

```json
{
  "timezone": "Europe/Berlin",
  "visible_from": 16,
  "visible_until": 22,
  "always_visible_folders": ["Personal"],
  "scheduled_folders": ["Friends", "Channels"],
  "other_folders": [],
  "new_folders_follow_schedule": true,
  "always_visible_chats": ["Team chat"],
  "delete_other_folders": false,
  "archive_everything_else": false,
  "mute_hidden_chats": false,
  "mute_archived_chats": false,
  "reaction_notifications": "keep",
  "paused": false
}
```

| Setting | Meaning |
|---|---|
| `timezone` | Your time zone, e.g. `Europe/London`, `America/New_York` |
| `visible_from`, `visible_until` | Whole hours. Scheduled folders are visible from `visible_from` until `visible_until`. A window over midnight works too (e.g. 20 → 2). |
| `always_visible_folders` | Folder names that are never hidden |
| `scheduled_folders` | Folder names that are hidden outside your hours |
| `other_folders` | Folder names that are left alone (or deleted during setup, see below) |
| `new_folders_follow_schedule` | `true`: every folder not listed as always visible or other is hidden outside your hours, including folders you make later |
| `always_visible_chats` | Groups, channels or bots that are never hidden. Part of the name is enough, case doesn't matter. If you archive one yourself, it stays archived. |
| `delete_other_folders` | Setup only: delete the folders that are neither always visible nor scheduled (all folders are backed up first) |
| `archive_everything_else` | Setup only: archive every group, channel and bot that isn't in a listed folder |
| `mute_hidden_chats` | Mute scheduled chats while hidden. See [Muting and the archive](#muting-and-the-archive). |
| `mute_archived_chats` | Setup only: mute everything in the archive. See [Muting and the archive](#muting-and-the-archive). |
| `reaction_notifications` | `keep` (don't touch), `contacts` or `off`: who may notify you about reactions to your messages. See [Reactions](#reactions-still-notify). |
| `paused` | `true`: the scheduled check does nothing and everything stays as it is |

Folder names must match the names in Telegram (case doesn't matter).

### 6. Try it

In **Actions → Mute O'Clock → Run workflow**, run these in order:

1. **`list`**: saves your folders and chats to `state/chats.json` so the settings page can show them.
2. **`plan`**: shows what setup would do. Changes nothing.
3. **`setup`**: only if you turned on any of the setup options. Otherwise skip it.
4. **`auto`**: hides or shows right now, depending on the time.

### 7. A free timer, so it runs on time

Your copy runs twice a day: when your hours begin and when they end. A free outside timer starts it: [cron-job.org](https://cron-job.org). (GitHub's own timer is too unreliable, so the workflow doesn't use it.)

**Easiest:** on the page, **Setup guide → step 7**. Make a free cron-job.org account, create an **API key** in its Settings (leave the IP addresses empty), paste it and press **Set up the timer**. The page creates the timer for you, using your GitHub key from step 6, and moves it when you change your hours on the settings page. Once connected, the same button is in Settings, section 2: **Set the timer to my hours**.

By hand: on cron-job.org press **Create cronjob** and set

- **URL:** `https://api.github.com/repos/YOURNAME/YOURCOPY/actions/workflows/muteoclock.yml/dispatches`
- **Execution schedule:** custom, every day at minute 1 of your two hours (e.g. 16:01 and 22:01), in your time zone. Change it when you change your hours.
- **Advanced → Request method:** POST
- **Headers:** `Authorization` = `Bearer github_pat_...` (your key: fine-grained, only your copy, **Actions** *Read and write*), and `Accept` = `application/vnd.github+json`
- **Request body:** `{"ref":"main","inputs":{"mode":"auto"}}`

Then **Test run**: status **204** means it worked.

## The settings page

`docs/index.html` is one self-contained page. It works in any browser, phone included. Open it at **https://muteoclock.pterodactyl.supplies/**, or download the file and open it. The page talks only to GitHub, from your browser; it has no server of its own.

1. Create a **fine-grained token** at GitHub → Settings → Developer settings → [Personal access tokens](https://github.com/settings/personal-access-tokens/new?name=Mute%20O%27Clock&expires_in=none&contents=write&actions=write) (this link fills in the permissions; you only pick the repository):
   - **Repository access:** only your Mute O'Clock repository
   - **Permissions:** *Contents* read and write, *Actions* read and write
2. On the page, enter `yourname/your-repo` and the token, then press **Connect**.
3. Pick hours, time zone, folders (Always / Schedule / Other) and always-visible chats.
4. Press **Save settings**, or one of the run buttons. They save first.

The token stays in your browser's local storage and is sent only to GitHub. Press **Forget token** on shared devices.

## Muting and the archive

Archiving and muting are two separate things in Telegram, and that matters here.

**By default, an archived chat that is *not muted* moves back to the main list when a new message arrives.** So a hidden group gets one message and is visible again, until the next run archives it again. Muted archived chats stay in the archive.

There are two ways to keep hidden chats hidden.

### Option A: one Telegram setting (recommended)

Open your **Archived Chats** → menu (⋮) → **Archive settings**, and turn on:

- **Unmuted chats → Always keep archived**
- **Chats from folders → Always keep archived**

Now archived chats stay archived, muted or not, and nobody's notification settings change. Names can differ slightly between app versions, and some archive options may need Telegram Premium.

### Option B: let Mute O'Clock mute

If you can't use the setting above:

- **`mute_hidden_chats`**: when a scheduled folder is hidden, its chats are also muted. When it comes back, each chat gets its old notification setting back (Mute O'Clock remembers which ones were already muted).
- **`mute_archived_chats`**: setup also mutes every chat in the archive, permanently. Use it together with `archive_everything_else` if you want the archive quiet and closed for good.

Telegram allows only about **100 mute changes per 15 minutes**. Muting hundreds of chats takes a while; Mute O'Clock waits out these pauses automatically.

### Reactions still notify

Muting a chat doesn't silence **reactions to your own messages**: Telegram still notifies you about them, even from muted and archived chats. Turn them off in Telegram → Settings → Notifications and Sounds → **Reactions** → Messages (or choose "My Contacts"). Or set `"reaction_notifications": "off"` (or `"contacts"`) and Mute O'Clock sets it for you on its next run.

### Related: muting by default

If your notifications for groups and channels are **off** (Telegram → Settings → Notifications), chats are muted unless you unmuted them one by one. Those are listed under **Exceptions** on the same screen. Deleting the exceptions puts every chat back to your default.

## Help

- **Rate limits.** Telegram limits how many chats an account can move in and out of the archive in a short time. Archiving hundreds at once (e.g. during setup) can block further moves for up to an hour. Mute O'Clock waits up to an hour; after that it stops, and the next run continues.
- **Pinned chats** lose their pin when they move to the archive.
- **Chats in a folder that were added one by one stay visible in that folder even when archived.** "Exclude archived" in a folder only applies to chats added by type. That's why Mute O'Clock deletes the scheduled folders instead of just archiving their chats.
- **Mentions and replies still notify in muted groups.** Telegram does this on purpose: a muted group still notifies you when someone @mentions you or replies to you, unless you muted that person's private chat. No account setting turns this off, so Mute O'Clock can't either. To quiet them, mute the person, leave the group, or use a Do not disturb schedule (below). In Telegram X (Android), a group's custom notification screen has a **Mentions and Replies** switch.
- **Pinned messages notify too**, even in muted groups. Turn this off in Telegram → Settings → Notifications and Sounds → Events → **Pinned Messages**. That switch is saved on that one phone (each device has its own), so Mute O'Clock can't change it or switch it by the clock.
- **Reactions** to your messages notify even from muted chats. To switch them off: Telegram → Settings → Notifications and Sounds → Reactions → turn off **Messages** (or set it to **My Contacts**). Or set `"reaction_notifications": "off"` and Mute O'Clock does it on its next run.
- **Group notifications only during your visible hours.** Make an Android **Do not disturb** schedule for the hidden hours (Samsung: Modes and Routines). Allow priority conversations or contacts through it: long-press a person's notification → **Priority**. Pins, mentions and other group alerts wait until the schedule ends; messages from people you marked still come through.
- **Runs only when the timer starts them.** Without the timer ([step 7](#7-a-free-timer-so-it-runs-on-time), or **Set the timer to my hours** on the settings page), nothing runs by itself; press **Apply now** on the settings page (or Actions → Mute O'Clock → Run workflow → `auto`). A folder you make or a chat you archive during the day is handled at the next run.
- **Restoring a deleted folder.** `state/backup_all_folders.json` holds every folder as it was before setup. Ask for help in an issue if you need to restore one.

## Pause, stop or disconnect

The settings page has buttons for all three:

- **Pause:** the scheduled check does nothing; everything stays as it is now. **Resume** goes back to your schedule.
- **Stop:** brings all folders and chats back and keeps them visible (pauses, then runs `show`).
- **Disconnect:** stops, forgets the key in that browser, and lists what's left to do:
  1. End the session in Telegram → Settings → Devices.
  2. Delete the page's key at GitHub → Settings → Developer settings → Personal access tokens.
  3. Delete your copy of the repository if you like.

Without the page: set `"paused": true` in `config.json`, and run **`show`** from Actions to bring everything back.

## License

MIT
