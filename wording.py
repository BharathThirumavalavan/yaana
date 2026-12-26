import re
from difflib import SequenceMatcher

CLOSE = 0.8
FILLER = set("a an the to of and that this it is are be user they their them very really".split())
CHANGES_MEANING = set("not no never t dont doesnt isnt without only unless except until but instead before after more less".split())
AMOUNTS = set("one two three four five six seven eight nine ten eleven twelve twenty thirty fifty hundred thousand half double "
              "first second once twice daily weekly monthly always all any every some".split())
SMALL_WORDS = FILLER | set("in on at by for from with was were do does did how what which who when where why we our you "
                           "your i my me should would can could".split())


def plain_words(text: str) -> list[str]:
    return re.findall(r"[^\W_]+", text.lower())


def meaning_words(text: str) -> list[str]:
    return [re.sub(r"(?<=\w\w\w)(?:ies|es|s|ing|ed|e)$", "", word) for word in plain_words(text) if word not in FILLER]


# a swapped word can turn a statement around ("before" for "after"), so words may only be added, or only dropped.
# None means the two are not close
def changed_words(one: str, other: str) -> set[str] | None:
    one, other = (re.sub("['’]", "", text) for text in (one, other))
    if plain_words(one) == plain_words(other):
        return set()
    first, second = meaning_words(one), meaning_words(other)
    match = SequenceMatcher(None, first, second, autojunk=False)
    changes = [change for change in match.get_opcodes() if change[0] != "equal"]
    changed = {word for _, a, b, c, d in changes for word in first[a:b] + second[c:d]}
    one_way = {change[0] for change in changes} in ({"insert"}, {"delete"}, set())
    same = match.ratio() >= CLOSE and one_way and not changed & CHANGES_MEANING and not any(re.search(r"\d", word) for word in changed)
    return changed if same else None


def is_close(one: str, other: str) -> bool:
    return changed_words(one, other) is not None


# a fact with another amount or name is a change of mind. Any word with a capital letter may be a name
def is_same_fact(one: str, other: str) -> bool:
    changed = changed_words(one, other)
    may_be_names = " ".join(re.findall(r"\w*[A-Z]\w*", f"{one} {other}"))
    return changed is not None and not changed & {*meaning_words(may_be_names), *meaning_words(" ".join(AMOUNTS))}
