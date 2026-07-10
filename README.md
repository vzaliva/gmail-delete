# gmail-delete

Permanently deletes **all** messages in a Gmail mailbox using the Gmail
API's `messages.batchDelete` (1,000 messages per call). Deletion bypasses
Trash and is **not recoverable** — there is no undo, and Google Vault holds
are the only thing that would preserve anything.

The target mailbox is passed as an argument:

```sh
uv run delete_all_gmail.py user@example.com
```

For ~200K messages expect the whole run to take roughly 5–10 minutes.

## Setup

Dependencies are declared inline in the script (PEP 723), so with
[uv](https://docs.astral.sh/uv/) installed there is nothing to set up —
`uv run delete_all_gmail.py` resolves and caches them automatically
(the script is also executable, so `./delete_all_gmail.py` works too).

The only one-time setup is creating an OAuth client:

1. Go to [console.cloud.google.com](https://console.cloud.google.com), create
   (or pick) a project **while signed in to your Workspace**.
2. **APIs & Services → Library** → enable **Gmail API**.
3. **APIs & Services → OAuth consent screen** → choose **Internal**
   (available because it's a Workspace org — skips Google's app verification).
4. **APIs & Services → Credentials → Create credentials → OAuth client ID** →
   type **Desktop app** → download the JSON and save it here as
   `credentials.json`.
5. Run it:

   ```sh
   uv run delete_all_gmail.py user@example.com
   ```

   A browser opens — sign in as the target mailbox (the script aborts if the
   signed-in account doesn't match the argument). The token is cached in
   `token.json`, so re-runs don't prompt again.

## Usage notes

- The script prints the mailbox address and message count, then asks you to
  type the address to confirm. Pass `--yes` to skip (for unattended runs).
- `--query "<gmail search>"` restricts deletion, e.g.
  `--query "before:2024/01/01"` — useful as a dry-ish run on a small slice
  before committing to everything.
- Safe to interrupt and re-run: it re-lists whatever is left and continues.
  It also does repeated sweeps until the mailbox lists empty, so mail arriving
  mid-run is caught.
- Rate limits (HTTP 429/5xx) are retried with exponential backoff
  automatically.
