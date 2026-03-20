#!/usr/bin/env python3
"""
Post a ClickUp task comment with @mentions.

Parses @Name references in the message body, resolves them against workspace
members (case-insensitive), and posts a structured comment with real ClickUp
mention tags that trigger notifications.

Usage:
    python3 clickup_mention_comment.py --task TASK_ID --workspace WORKSPACE_ID \
        --message "Hey @Roman Naidenko check this out"

    python3 clickup_mention_comment.py --task TASK_ID --workspace WORKSPACE_ID \
        --message "@Dana Hetté @Victor Cheung ready for review"

Environment:
    CLICKUP_API_TOKEN   - ClickUp personal API token (pk_...)
    CLICKUP_WORKSPACE   - Default workspace ID (optional, overridden by --workspace)

Requires: restish on PATH, requests, python-dotenv
"""

import os
import sys
import json
import argparse
import subprocess
import requests

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass  # dotenv is optional if env vars are set directly


def get_token():
    token = os.environ.get("CLICKUP_API_TOKEN")
    if not token:
        print("Error: CLICKUP_API_TOKEN environment variable not set.")
        print("Get your token from ClickUp > Settings > ClickUp API > Personal API Tokens")
        sys.exit(1)
    return token


def fetch_members(workspace_id):
    """Fetch all workspace members and return as list of {id, username, email}."""
    url = f"https://api.clickup.com/api/v2/team/{workspace_id}"
    resp = requests.get(url, headers={"Authorization": get_token()}, timeout=10)
    if not resp.ok:
        print(f"Error fetching members: {resp.status_code} {resp.text}")
        sys.exit(1)
    members = []
    for m in resp.json().get("team", {}).get("members", []):
        u = m.get("user", {})
        members.append({
            "id": u.get("id"),
            "username": u.get("username") or "",
            "email": u.get("email") or ""
        })
    return members


def resolve_mentions(message, members):
    """Parse @Name references and build the structured comment array.

    Returns (comment_array, resolved_names).
    Matching is case-insensitive. Tries longest match first to handle
    multi-word names like "@Dana Hetté" before "@Dana".
    """
    sorted_members = sorted(members, key=lambda m: len(m["username"]), reverse=True)

    name_map = {}
    for m in sorted_members:
        if m["username"]:
            name_map[m["username"].lower()] = m

    mentions_found = []
    i = 0
    while i < len(message):
        if message[i] == '@':
            matched = None
            for name_lower, member in name_map.items():
                candidate = message[i+1:i+1+len(member["username"])]
                if candidate.lower() == name_lower:
                    end_pos = i + 1 + len(member["username"])
                    if end_pos >= len(message) or not message[end_pos].isalpha():
                        matched = (i, end_pos, member)
                        break
            if matched:
                mentions_found.append(matched)
                i = matched[1]
                continue
        i += 1

    if not mentions_found:
        return [{"text": message}], []

    comment = []
    resolved = []
    last_end = 0
    for start, end, member in sorted(mentions_found, key=lambda x: x[0]):
        if start > last_end:
            comment.append({"text": message[last_end:start]})
        comment.append({"type": "tag", "user": {"id": member["id"]}})
        resolved.append(member["username"])
        last_end = end

    if last_end < len(message):
        comment.append({"text": message[last_end:]})

    return comment, resolved


def post_comment(task_id, comment_array):
    """Post the structured comment via Restish."""
    payload = json.dumps({"comment": comment_array})
    result = subprocess.run(
        ["restish", "post", f"clickup-v2/task/{task_id}/comment"],
        input=payload,
        capture_output=True,
        text=True
    )
    if result.returncode != 0:
        print(f"Error posting comment: {result.stderr}")
        sys.exit(1)
    return json.loads(result.stdout) if result.stdout.strip() else {}


def run(task_id, workspace_id, message):
    """Main entry point for programmatic use."""
    members = fetch_members(workspace_id)
    comment_array, resolved = resolve_mentions(message, members)

    if resolved:
        print(f"Mentioning: {', '.join(resolved)}")
    else:
        print("No @mentions resolved (posting as plain text)")

    result = post_comment(task_id, comment_array)
    comment_id = result.get("id", "unknown")
    print(f"Comment posted to task {task_id} (comment ID: {comment_id})")
    return result


def main():
    parser = argparse.ArgumentParser(
        description="Post a ClickUp task comment with real @mentions"
    )
    parser.add_argument("--task", required=True, help="ClickUp task ID")
    parser.add_argument(
        "--workspace",
        default=os.environ.get("CLICKUP_WORKSPACE"),
        help="Workspace ID (or set CLICKUP_WORKSPACE env var)"
    )
    parser.add_argument(
        "--message", required=True,
        help='Comment body with @Name mentions (e.g., "Hey @Alice check this")'
    )
    args = parser.parse_args()

    if not args.workspace:
        print("Error: --workspace required (or set CLICKUP_WORKSPACE env var)")
        print("Find yours in the URL: https://app.clickup.com/WORKSPACE_ID/home")
        sys.exit(1)

    run(args.task, args.workspace, args.message)


if __name__ == "__main__":
    main()
