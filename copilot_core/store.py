"""Local storage. Everything stays on the user's computer; delete_all() wipes it."""

import json
import shutil
from pathlib import Path

from . import config
from .cards import render_card


class ProfileStore:
    def __init__(self, root: Path | None = None):
        self.root = Path(root or config.DATA_DIR)
        self.cards_dir = self.root / "cards"
        self.cards_dir.mkdir(parents=True, exist_ok=True)

    # --- profile ---
    @property
    def profile_path(self):
        return self.root / "profile.json"

    def save_profile(self, profile: dict):
        self.profile_path.write_text(json.dumps(profile, indent=2, ensure_ascii=False), encoding="utf-8")

    def load_profile(self) -> dict:
        return json.loads(self.profile_path.read_text(encoding="utf-8")) if self.profile_path.exists() else {}

    # --- cards ---
    def save_card(self, card: dict):
        (self.cards_dir / f"{card['id']}.json").write_text(
            json.dumps(card, indent=2, ensure_ascii=False), encoding="utf-8")

    def load_cards(self) -> list:
        return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(self.cards_dir.glob("*.json"))]

    def card_path(self, card_id: str) -> Path:
        return self.cards_dir / f"{card_id}.json"

    def confirm(self, card_id: str | None = None):
        """Mark the profile (card_id=None) or one card as reviewed by the user."""
        if card_id is None:
            p = self.load_profile()
            p["confirmed_by_user"] = True
            self.save_profile(p)
            return
        path = self.card_path(card_id)
        card = json.loads(path.read_text(encoding="utf-8"))
        card["confirmed_by_user"] = True
        self.save_card(card)

    def delete_card(self, card_id: str):
        self.card_path(card_id).unlink(missing_ok=True)

    def delete_all(self):
        shutil.rmtree(self.root, ignore_errors=True)

    # --- context for live answers ---
    def context(self, job: str = "") -> str:
        """The block that gets prompt-cached at the start of every live session."""
        p = self.load_profile()
        parts = ["# Candidate profile"]
        if p:
            parts.append(f"Name: {p.get('name')} | {p.get('headline', '')}")
            parts.append(f"Summary: {p.get('summary', '')}")
            for e in p.get("experience", []):
                parts.append(f"- {e.get('title')} at {e.get('company')} ({e.get('start')}-{e.get('end')}): "
                             + "; ".join(e.get("bullets", [])))
            for ed in p.get("education", []):
                parts.append(f"- {ed.get('degree')} {ed.get('field')}, {ed.get('school')} ({ed.get('end')})")
            parts.append(f"Skills: {p.get('skills', {})}")
        for card in self.load_cards():
            parts.append(render_card(card))
        if job:
            parts.append(f"# Target job\n{job}")
        return "\n".join(parts)

    @staticmethod
    def estimate_tokens(text: str) -> int:
        return len(text) // 4
