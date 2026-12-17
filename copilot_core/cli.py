"""Command line for the profile engine.

  copilot resume my_resume.pdf
  copilot repo https://github.com/me/project --github-user me
  copilot folder ./my_project --name "My Project"
  copilot show
  copilot confirm [CARD_ID]
  copilot context --job job_description.txt
  copilot delete-all
"""

import argparse
import json
import sys
from pathlib import Path

from .store import ProfileStore


def _llm():
    from .llm import LLM
    return LLM()


def _cost(llm):
    u = llm.usage
    # Opus 5.5 list prices per 1M tokens: $4 in, $20 out, $0.20 cache hit (cache write approx 1.25x in)
    usd = (u["input_tokens"] * 4 + u["output_tokens"] * 20 + u["cache_read_input_tokens"] * 0.20
           + u["cache_creation_input_tokens"] * 5) / 1e6
    return f"tokens in {u['input_tokens']:,} / out {u['output_tokens']:,} - about ${usd:.2f}"


def main(argv=None):
    ap = argparse.ArgumentParser(prog="copilot", description="Interview copilot - profile engine")
    sub = ap.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("resume", help="read a resume (PDF, DOCX, TXT, MD)")
    a.add_argument("path")
    a = sub.add_parser("repo", help="read a GitHub repo and write a project card")
    a.add_argument("url")
    a.add_argument("--github-user", default="", help="your GitHub username, to find YOUR commits")
    a = sub.add_parser("folder", help="read a local project folder and write a project card")
    a.add_argument("path")
    a.add_argument("--name", default="")
    sub.add_parser("show", help="list the profile and cards")
    a = sub.add_parser("confirm", help="mark the profile or a card as reviewed")
    a.add_argument("card_id", nargs="?")
    a = sub.add_parser("context", help="print the context block used in live sessions")
    a.add_argument("--job", help="file with the job description")
    sub.add_parser("delete-all", help="delete everything stored on this computer")

    args = ap.parse_args(argv)
    store = ProfileStore()

    if args.cmd == "resume":
        from .resume import parse_resume
        llm = _llm()
        profile = parse_resume(llm, Path(args.path))
        store.save_profile(profile)
        print(f"Saved profile for {profile.get('name') or 'unknown'} -> {store.profile_path}")
        print("Review and edit that file, then run: copilot confirm")
        print(_cost(llm))

    elif args.cmd in ("repo", "folder"):
        from .cards import generate_card
        from .github_ingest import GitHubClient, fetch_local
        profile = store.load_profile()
        if args.cmd == "repo":
            user = args.github_user or profile.get("github_username", "")
            bundle = GitHubClient().fetch(args.url, github_user=user)
        else:
            bundle = fetch_local(Path(args.path), args.name)
        print(f"Read {len(bundle.files)} files from {bundle.name}"
              f" ({bundle.skipped_for_budget} skipped for size), {len(bundle.user_commits)} of your commits")
        llm = _llm()
        card = generate_card(llm, bundle, profile)
        store.save_card(card)
        print(f"Saved card '{card['id']}' -> {store.card_path(card['id'])}")
        if card.get("needs_confirmation"):
            print("Please confirm or fill in:")
            for item in card["needs_confirmation"]:
                print(f"  - {item}")
        print(f"Then run: copilot confirm {card['id']}")
        print(_cost(llm))

    elif args.cmd == "show":
        p = store.load_profile()
        print(f"Profile: {p.get('name', '(none)')} - confirmed: {p.get('confirmed_by_user', False)}")
        for c in store.load_cards():
            print(f"  card {c['id']}: {c.get('one_liner', '')[:70]} - confirmed: {c.get('confirmed_by_user')}")

    elif args.cmd == "confirm":
        store.confirm(args.card_id)
        print("Confirmed.")

    elif args.cmd == "context":
        job = Path(args.job).read_text(encoding="utf-8") if args.job else ""
        text = store.context(job)
        print(text)
        print(f"\n[~{store.estimate_tokens(text):,} tokens]", file=sys.stderr)

    elif args.cmd == "delete-all":
        if input("Delete your profile and all cards from this computer? (yes/no) ").strip().lower() == "yes":
            store.delete_all()
            print("Deleted.")


if __name__ == "__main__":
    main()
