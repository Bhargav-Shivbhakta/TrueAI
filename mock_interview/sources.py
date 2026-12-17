"""Checks that a stronger answer only claims what the candidate's profile shows.

The live rule (live/answerer.unsourced_claims) asks only that a past-tense claim carries a source tag. A
debrief answer is read at leisure and may be repeated in a real interview, so it is held to more: the tag
must name something that is in the profile, and every number in a profile-sourced line must appear in the
profile. Lines that fail are flagged to the user, never shown as fact.
"""

import re

from live.answerer import unsourced_claims

PROFILE_TAG = re.compile(r"\[(Project|Experience|Resume|Education):\s*([^\]]+)\]", re.IGNORECASE)
_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
# Claims the live pattern misses: a line that opens with a past-tense verb and no pronoun ("Led a team of 8"),
# or a team or company doing something ("My team at Acme shipped ...").
_EXTRA_CLAIM = re.compile(
    r"^(?:led|built|wrote|ran|shipped|designed|created|managed|owned|delivered|launched|migrated|mentored|"
    r"grew|drove|cut|reduced|increased|improved|scaled|founded|won|worked)\b"
    r"|\b(?:my|our)\s+(?:team|company|group|manager|startup|lab)\b.*?\b(?:\w+ed|built|led|ran|shipped|cut|grew|"
    r"won|drove|made|wrote)\b",
    re.IGNORECASE,
)
_EXEMPT = ("not in your profile", "make this yours")
_HONEST = "not in your profile"


def _norm(text: str) -> str:
    return " ".join(re.sub(r"[^\w%.]+", " ", text.lower()).split())


def _numbers(text: str) -> set[str]:
    return {n.replace(",", "") for n in _NUMBER.findall(text)}


def _source_in_profile(name: str, profile_norm: str) -> bool:
    name_norm = _norm(name)
    if name_norm and name_norm in profile_norm:
        return True
    words = [w for w in name_norm.split() if len(w) >= 3]
    return bool(words) and all(re.search(rf"\b{re.escape(w)}\b", profile_norm) for w in words)


def flag_unsupported_lines(answer: str, profile: str) -> list[str]:
    """Lines of a stronger answer that claim something the profile does not support."""
    profile_norm, profile_nums = _norm(profile), _numbers(profile)
    no_source = set(unsourced_claims(answer))
    flagged = []
    for line in answer.splitlines():
        text = line.strip(" -*\t")
        if not text:
            continue
        tags = PROFILE_TAG.findall(text)
        exempt = text.lower().startswith(_EXEMPT)
        bad = text in no_source
        bad = bad or (not exempt and not tags and bool(_EXTRA_CLAIM.search(text)))
        bad = bad or any(not _source_in_profile(name, profile_norm) for _, name in tags)
        if tags or text.lower().startswith(_HONEST):  # a profile fact or an honest line: no new numbers
            bad = bad or bool(_numbers(PROFILE_TAG.sub("", text)) - profile_nums)
        if bad:
            flagged.append(text)
    return flagged
