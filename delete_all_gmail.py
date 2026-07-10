#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = [
#     "google-api-python-client>=2.100",
#     "google-auth>=2.23",
#     "google-auth-oauthlib>=1.1",
# ]
# ///
"""Permanently delete ALL messages in a Gmail mailbox.

Uses users.messages.batchDelete (1000 ids per call), which permanently
deletes messages, bypassing Trash. This is NOT reversible.

The target mailbox is passed as a positional argument; it is used as a login
hint and verified against the signed-in account.

Auth: needs credentials.json (Desktop OAuth client) in the working directory;
opens a browser on first run and caches the token in token.json.

Examples:
  uv run delete_all_gmail.py user@example.com      # delete everything
  uv run delete_all_gmail.py user@example.com --query "before:2024/01/01"
"""

import argparse
import os
import random
import sys
import time

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

SCOPES = ["https://mail.google.com/"]  # full scope: required by delete/batchDelete
LIST_PAGE_SIZE = 500      # API maximum for messages.list
BATCH_DELETE_SIZE = 1000  # API maximum for messages.batchDelete


def get_credentials(args):
    creds = None
    if os.path.exists(args.token):
        creds = Credentials.from_authorized_user_file(args.token, SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not os.path.exists(args.credentials):
                sys.exit(
                    f"{args.credentials} not found.\n"
                    "Create an OAuth client first (see README):\n"
                    "  1. console.cloud.google.com -> pick/create a project\n"
                    "  2. enable the Gmail API (APIs & Services -> Library)\n"
                    "  3. OAuth consent screen -> Internal\n"
                    "  4. Credentials -> Create credentials -> OAuth client ID\n"
                    f"     -> Desktop app -> download JSON as {args.credentials}"
                )
            flow = InstalledAppFlow.from_client_secrets_file(args.credentials, SCOPES)
            creds = flow.run_local_server(port=0, login_hint=args.mailbox)
        with open(args.token, "w") as f:
            f.write(creds.to_json())
    return creds


def execute_with_backoff(request, what, max_tries=8):
    """Execute an API request, retrying rate-limit and server errors."""
    for attempt in range(max_tries):
        try:
            return request.execute()
        except HttpError as e:
            status = e.resp.status
            retryable = status in (429, 500, 502, 503) or (
                status == 403 and b"ateLimit" in e.content
            )
            if not retryable or attempt == max_tries - 1:
                raise
            delay = min(2**attempt, 32) + random.random()
            print(f"  {what}: HTTP {status}, retrying in {delay:.1f}s", file=sys.stderr)
            time.sleep(delay)


def list_all_ids(svc, query):
    """Return every message id in the mailbox (including Spam and Trash)."""
    ids = []
    token = None
    pages = 0
    while True:
        resp = execute_with_backoff(
            svc.users()
            .messages()
            .list(
                userId="me",
                maxResults=LIST_PAGE_SIZE,
                includeSpamTrash=True,
                q=query,
                pageToken=token,
                fields="nextPageToken,messages/id",
            ),
            "messages.list",
        )
        ids.extend(m["id"] for m in resp.get("messages", []))
        pages += 1
        if pages % 20 == 0:
            print(f"  listed {len(ids)} message ids so far...")
        token = resp.get("nextPageToken")
        if not token:
            return ids


def batch_delete(svc, ids):
    """Delete up to 1000 ids; bisect around any bad id. Returns count deleted."""
    try:
        execute_with_backoff(
            svc.users().messages().batchDelete(userId="me", body={"ids": ids}),
            "batchDelete",
        )
        return len(ids)
    except HttpError as e:
        if e.resp.status in (400, 404):
            if len(ids) == 1:
                print(f"  skipping undeletable id {ids[0]}", file=sys.stderr)
                return 0
            mid = len(ids) // 2
            return batch_delete(svc, ids[:mid]) + batch_delete(svc, ids[mid:])
        raise


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mailbox",
                    help="email address of the mailbox to empty")
    ap.add_argument("--credentials", default="credentials.json",
                    help="OAuth client secrets file (default: credentials.json)")
    ap.add_argument("--token", default="token.json",
                    help="OAuth token cache file (default: token.json)")
    ap.add_argument("--query", default=None,
                    help="only delete messages matching this Gmail search query "
                         "(default: delete EVERYTHING)")
    ap.add_argument("--yes", action="store_true",
                    help="skip the interactive confirmation prompt")
    args = ap.parse_args()

    svc = build("gmail", "v1", credentials=get_credentials(args), cache_discovery=False)

    profile = execute_with_backoff(svc.users().getProfile(userId="me"), "getProfile")
    email = profile["emailAddress"]
    if email.lower() != args.mailbox.lower():
        sys.exit(f"Authenticated as {email}, but target is {args.mailbox}. "
                 f"Delete {args.token} and re-run to sign in as the right account.")
    total = profile.get("messagesTotal", "?")
    scope = f'messages matching "{args.query}"' if args.query else "ALL messages"
    print(f"Target mailbox : {email}")
    print(f"Messages total : {total}")
    print(f"Will PERMANENTLY delete {scope} (bypasses Trash, NOT recoverable).")

    if not args.yes:
        typed = input(f"Type the mailbox address ({email}) to confirm: ").strip()
        if typed != email:
            sys.exit("Confirmation failed, aborting.")

    started = time.time()
    deleted = 0
    sweep = 0
    while True:
        sweep += 1
        print(f"Sweep {sweep}: listing message ids...")
        ids = list_all_ids(svc, args.query)
        if not ids:
            break
        print(f"Sweep {sweep}: {len(ids)} messages to delete")
        for i in range(0, len(ids), BATCH_DELETE_SIZE):
            deleted += batch_delete(svc, ids[i : i + BATCH_DELETE_SIZE])
            elapsed = time.time() - started
            rate = deleted / elapsed if elapsed else 0
            print(f"  deleted {deleted} ({rate:.0f} msg/s)")

    print(f"Done. Permanently deleted {deleted} messages "
          f"in {time.time() - started:.0f}s.")


if __name__ == "__main__":
    main()
