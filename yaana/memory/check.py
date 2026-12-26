import getpass
import platform
import re
import unicodedata
from collections.abc import Callable
from pathlib import Path

MAX_LENGTH = 200


class Refused(ValueError):
    pass


SECRET = "it looks like it holds a password, key or token. Leave the value out"
PRIVATE_LINK = "it holds a link with a query, which can carry a key. Name the page instead"
CONTACT = "it holds an email address or account. Leave it out"
NUMBER = "it holds a long number, such as a phone, card or account number. Leave it out"
ADDRESS = "it holds a network or postal address. Leave it out"
PATH = "it holds a path on this computer. Name the file from the project's folder instead"

SECRET_NAME = r"(?:pass(?:word|wd|code|phrase)?|pwd|secret|credential|token|cookie|session[ _-]?id|(?:api|access|private|secret|auth|account)[ _-]?key|otp|pin)s?"
# "the password is never stored" is a rule about passwords, "the password is sunflower" is a password
RULE_WORDS = r"(?:not|never|always|only|no|required|optional|needed|stored|kept|saved|hashed|encrypted|hidden|masked|checked|read|asked|typed|sent|set|used|shown|valid|invalid|missing|expired|empty|rotated|refreshed|removed|a|an|the|in|at|on|by|from|per|too|still|now|also|part|and|or)"

PATTERNS = [
    (SECRET, r"-----BEGIN [A-Z ]*KEY"),
    (SECRET, r"\beyJ[\w-]{8,}\.[\w-]{8,}"),
    (SECRET, r"\b(?:sk|pk|rk|gh[opsur]|github_pat|glpat|xox[a-z]|hf|lin_api|npm|sq[pua]|nvapi|gsk|whsec|figd|ntn|secret)[-_](?=\S*\d)[\w.-]{14,}"),
    (SECRET, r"\b(?:(?:AKIA|ASIA)[A-Z0-9]{12,}|AIza[\w-]{20,}|ya29\.[\w-]{10,})"),
    (SECRET, r"\w+://[^\s/@]+@"),
    (SECRET, r"(?i)\b(?:bearer|basic)\s+(?=\S*[\d=])[\w.~+/=-]{12,}"),
    (SECRET, rf"(?i)(?:\b|_){SECRET_NAME}(?:_\w+)?[\"'`]?\s*[:=]\s*(?!{RULE_WORDS}\b)\S{{3,}}"),
    (SECRET, rf"(?i)(?:\b|_){SECRET_NAME}(?:\s+(?:for|of|to|on)(?:\s+[\w.-]+){{1,4}}?)?\s+(?:is|are|was)\s+(?!{RULE_WORDS}\b)\S{{3,}}"),
    (SECRET, r"(?i)\b(?:pin|otp|passcode|password|code)\s+(?:is\s+)?\d{4,}\b"),
    (SECRET, r"(?i)\b[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\b"),
    (SECRET, r"(?i)\b(?=[a-f]*\d)(?=\d*[a-f])[a-f0-9]{16,}\b"),
    (SECRET, r"\b(?=\w*\d)(?=\w*[A-Z])(?=\w*[a-z])\w{20,}\b"),
    (PRIVATE_LINK, r"\w+://\S+\?\S"),
    (CONTACT, r"(?i)[\w.+-]+@(?!latest\b|next\b|beta\b)[a-z][\w-]*"),
    (ADDRESS, r"\b(?!127\.0\.0\.1\b|0\.0\.0\.0\b)(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)\b"),
    (ADDRESS, r"(?i)\b(?:[0-9a-f]{1,4}:){4,}[0-9a-f:]+"),
    (ADDRESS, r"\b\d{1,5}[A-Za-z]?\s+(?:[A-Z][a-z]+\s+){1,3}(?:Street|St|Road|Rd|Avenue|Ave|Lane|Drive|Nagar)\b"),
    (PATH, r"(?i)\b[a-z]:[\\/](?!/)"),
    (PATH, r"(?i)(?<![\w.])/(?:home|users|root|[a-z]/users|mnt/[a-z])/\w"),
    (PATH, r"\\\\\w+\\\w"),
]
# letters and marks that show as nothing, such as variation selectors and Hangul fillers
BLANK = re.compile("[\u034f\u115f\u1160\u17b4\u17b5\u180b-\u180f\u2800\u3164\ufe00-\ufe0f\uffa0\U000e0100-\U000e01ef]")
DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
LONG_NUMBER = re.compile(r"\+?\(?\d(?:[\s().-]{0,2}\d){9,}")

HARMLESS_PHRASES = re.compile(
    r"(?i)\b(?:health[ -]?checks?|stress[ -]tests?|rich[ -]text|poor contrast|lazy[ -]load\w*|technical debt|smart quotes)\b")
SENSITIVE = {
    "health": r"health|ill|illness|sick|sickness|disease|disorder|diagnos\w*|adhd|autis\w*|dyslexi\w*|depress\w*|anxi\w*|"
              r"medicat\w*|medicine|therap\w*|hospital|pregnan\w*|disability|disabilities|insomnia|cancer|diabet\w*|"
              r"addict\w*|alcohol\w*|mental\w*|burnout|burned out|migraines?",
    "beliefs or background": r"religio\w*|politic\w*|christian\w*|muslims?|islam\w*|hindu\w*|jew|jews|jewish|buddhis\w*|"
                             r"atheis\w*|church|mosque|pray\w*|god|vote[sd]?|voter|left-wing|right-wing|democrats?|"
                             r"republicans?|communis\w*|socialis\w*|beliefs?|faith|ethnic\w*|caste|racial|gay|lesbian|"
                             r"bisexual|transgender|sexual\w*|immigra\w*|criminal|convicted",
    "money": r"salar(?:y|ies)|wages?|income|debts?|loans?|mortgage|savings|rich|poor|afford\w*|is broke|bankrupt\w*|"
             r"wealth\w*|net worth|earns?|money|financ\w*",
    "mood": r"angry|anger|upset|sad|unhappy|stressed|frustrat\w*|irritat\w*|annoyed|moody|mood|tired|exhausted|lonely|"
            r"afraid|scared|worried|nervous|emotional\w*|overwhelmed|bored",
    "character": r"lazy|impatien\w*|stubborn\w*|arrogan\w*|rude|perfectionis\w*|careless\w*|smart|stupid\w*|clever|dumb|"
                 r"intelligen\w*|genius|incompeten\w*|unskilled|disorgani[sz]ed|aggressive|shy|introver\w*|"
                 r"extrover\w*|selfish|dishonest|personality|temperament|naive",
}
A_PERSON = re.compile(r"(?i)\b(?:i|i'm|my|me|he|she|his|her|they|the (?:user|owner|developer)(?:'s)?|user (?:is|has|feels|was))\b")
COMMON_ACCOUNTS = {"user", "admin", "root", "administrator", "runner", "build", "test", "home", "will", "mark", "dev", "guest", "default"}


def names_of_this_computer() -> set[str]:
    names = {Path.home().name.lower(), platform.node().lower()}
    try:
        names.add(getpass.getuser().lower())
    except (OSError, KeyError, ImportError):
        # some containers run without an account name
        names.discard("")
    return {name for name in names if len(name) > 2 and name not in COMMON_ACCOUNTS}


def is_hidden(character: str) -> bool:
    if character in "\n\r\t":
        return False
    return unicodedata.category(character) in ("Cc", "Cf", "Cn", "Co", "Cs") or BLANK.match(character) is not None


# hidden characters could carry instructions past the user, or hide a secret from the patterns
def as_seen(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    return text.translate({ord(character): None for character in set(text) if is_hidden(character)})


def one_line(text: str) -> str:
    return " ".join(as_seen(text).split())


def private_part(text: str) -> str | None:
    for reason, pattern in PATTERNS:
        if re.search(pattern, text):
            return reason
    if LONG_NUMBER.search(DATE.sub("date", text)):
        return NUMBER
    if any(re.search(rf"(?i)(?<!\w){re.escape(name)}(?!\w)", text) for name in names_of_this_computer()):
        return "it holds this computer's name or account name. Leave it out"
    return None


def sensitive_part(text: str) -> str | None:
    text = HARMLESS_PHRASES.sub("", text)
    for subject, words in SENSITIVE.items():
        found = re.search(rf"(?i)\b(?:{words})\b", text)
        if found:
            return f'"{found[0]}" is about {subject}, which is never kept about a person. Say what to do instead, without it'
    return None


def checked(text: object, *checks: Callable[[str], str | None]) -> str:
    if not isinstance(text, str):
        raise Refused("Not saved: the text must be words.")
    text = one_line(text)
    if len(text) > MAX_LENGTH:
        raise Refused(f"Not saved: it has {len(text)} characters, and {MAX_LENGTH} is the most. Say it in one short sentence.")
    for check in checks:
        reason = check(text)
        if reason:
            raise Refused(f"Not saved: {reason}.")
    return text


def about_the_user(text: object) -> str:
    return checked(text, private_part, sensitive_part)


def about_a_project(text: object) -> str:
    return checked(text, private_part, lambda words: sensitive_part(words) if A_PERSON.search(words) else None)
