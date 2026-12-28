from functools import lru_cache

from yaana.memory import store

# how many memories stand around the one in the middle
WIDE, NARROW = 12, 6
PROJECT, TOPIC, SEARCH, REST = "project:", "topic:", "search:", "rest"
YOU, WORDS = "you", "words"


def uses(text: str, word: str) -> bool:
    looked_for, words = store.meaning_words(word), store.meaning_words(text)
    return bool(looked_for) and any(words[place:place + len(looked_for)] == looked_for for place in range(len(words)))


# "logs" and "log" are one topic
@lru_cache(maxsize=4096)
def topic_id(topic: str) -> str:
    return TOPIC + " ".join(store.meaning_words(topic) or store.plain_words(topic))


def label_of(row: dict) -> str:
    return f"“{row['word']}”: {row['text']}" if row["word"] else row["text"]


def home_of(row: dict) -> str:
    return PROJECT + row["project"] if row["project"] else WORDS if row["word"] else YOU


# A path says where the user is: a home (a project, "you", "words" or a search), a topic in it, then one memory.
# Every place on the way holds few enough things to look at, and every memory is in one of them.
class Places:
    # what the user marked wrong is not on the map. What is in use comes first, each time the newest first
    def __init__(self, stored: list[dict], names: dict[str, str]) -> None:
        kept = [row for row in reversed(stored) if row["answer"] != "wrong"]
        kept.sort(key=lambda row: row["last"], reverse=True)
        kept.sort(key=lambda row: (row["past"], not row["used"]))
        self.rows = {row["id"]: row for row in kept}
        self.names = names
        self.homes: dict[str, list[str]] = {YOU: [], WORDS: []}
        for name, row in self.rows.items():
            self.homes.setdefault(home_of(row), []).append(name)
        self.homes = {home: members for home, members in self.homes.items() if members}
        self.topics_in: dict[str, dict[str, list[str]]] = {}
        self.topic_names: dict[str, str] = {}

    # a home that fits in one view needs no topics
    def topics(self, home: str) -> dict[str, list[str]]:
        if home not in self.topics_in:
            self.topics_in[home] = self.sort_by_topic(self.homes.get(home, []))
        return self.topics_in[home]

    def sort_by_topic(self, members: list[str]) -> dict[str, list[str]]:
        if len(members) <= WIDE:
            return {}
        found: dict[str, list[str]] = {}
        for name in members:
            for topic in dict.fromkeys(topic_id(topic) for topic in self.rows[name]["topics"]):
                found.setdefault(topic, []).append(name)
            for topic in self.rows[name]["topics"]:
                self.topic_names.setdefault(topic_id(topic), topic)
        shared = {topic: found[topic] for topic in sorted(found, key=lambda topic: (-len(found[topic]), topic)) if len(found[topic]) > 1}
        placed = {name for group in shared.values() for name in group}
        rest = [name for name in members if name not in placed]
        return {**shared, REST: rest} if shared and rest else shared

    def search(self, text: str) -> list[str]:
        words = text.casefold().split()

        def said(row: dict) -> str:
            return " ".join([label_of(row), *row["topics"], self.names.get(row["project"], "")]).casefold()
        return [name for name, row in self.rows.items() if words and all(word in said(row) for word in words)]

    # what stands around the last place of a path
    def around(self, path: list[str]) -> list[str]:
        if not path:
            return [*(home for home in (YOU, WORDS) if home in self.homes),
                    *sorted((home for home in self.homes if home.startswith(PROJECT)), key=lambda home: (-len(self.homes[home]), self.label(home)))]
        last = path[-1]
        if last in self.rows:
            return list(self.connections(last))
        if last.startswith(SEARCH):
            return self.search(last.removeprefix(SEARCH))
        if len(path) == 1:
            return list(self.topics(last)) or self.homes[last]
        return self.topics(path[0])[last]

    # as much of a path as still exists: a memory can be marked wrong or merged while the page is open
    def existing(self, path: list[str]) -> list[str]:
        good: list[str] = []
        for name in path:
            is_group = name in self.homes or name.startswith(SEARCH) if not good else len(good) == 1 and name in self.topics(good[0])
            if not is_group and not (good and name in self.rows):
                break
            good.append(name)
            if name in self.rows:
                break
        return good

    def path_to(self, name: str) -> list[str]:
        home = home_of(self.rows[name])
        return [home, *[topic for topic, members in self.topics(home).items() if name in members][:1], name]

    # every connection is something that is stored: the project, a topic, what replaced it, or a word that is used in it
    def connections(self, name: str) -> dict[str, str]:
        row, home = self.rows[name], home_of(self.rows[name])
        found = {home: "Its project" if row["project"] else "Where it belongs"}
        found |= {topic: "Its topic" for topic, members in self.topics(home).items() if topic != REST and name in members}
        if row["replaced_by"] in self.rows:
            found[row["replaced_by"]] = "Newer, replaced this one"
        for other, known in self.rows.items():
            if known["replaced_by"] == name:
                found[other] = "Older, replaced by this one"
            elif row["word"] and not row["past"] and known["project"] and uses(label_of(known), row["word"]):
                found[other] = "Uses this word"
            elif known["word"] and not known["past"] and row["project"] and uses(label_of(row), known["word"]):
                found[other] = "Your word, used here"
        return found

    def label(self, name: str) -> str:
        if name in self.rows:
            return label_of(self.rows[name])
        if name.startswith(PROJECT):
            key = name.removeprefix(PROJECT)
            return self.names.get(key, key)
        if name.startswith(SEARCH):
            return f"“{name.removeprefix(SEARCH)}”"
        return {YOU: "About you", WORDS: "Your words", REST: "Other"}.get(name) or self.topic_names[name]

    def show(self, name: str, path: list[str], detail: str = "") -> dict:
        shown = {"id": name, "label": self.label(name), "path": path}
        if name in self.rows:
            row = self.rows[name]
            return {**shown, "kind": "thought" if row["used"] or row["past"] else "new", "past": row["past"], "detail": detail or f"Said on {row['last']}",
                    "size": min(32, 12 + 2 * row["chats"])}
        members = self.around(path) if len(path) > 1 or name.startswith(SEARCH) else self.homes[name]
        return {**shown, "kind": "source", "past": False, "holds": len(members), "detail": detail, "size": round(12 + 28 * min(1, len(members) / 400) ** 0.5)}


def look(stored: list[dict], names: dict[str, str], path: list[str], page: int, narrow: bool) -> dict:
    places, most = Places(stored, names), NARROW if narrow else WIDE
    path = places.existing([str(name) for name in path])
    around = [places.around(path[:deep]) for deep in range(len(path) + 1)]
    names_here, last = around[-1], path[-1] if path else None
    page = max(0, min(page, (len(names_here) - 1) // most))
    why = places.connections(last) if last in places.rows else {}

    def path_of(name: str) -> list[str]:
        if not why:
            return [*path, name]
        return places.path_to(name) if name in places.rows else [name] if name in places.homes else [home_of(places.rows[last]), name]

    # going back opens the part of the list that was left
    steps = [{"label": "All memories", "path": []}, *({"label": places.label(name), "path": path[:deep + 1]} for deep, name in enumerate(path))]
    for deep, name in enumerate(path):
        steps[deep]["page"] = around[deep].index(name) // most if name in around[deep] else 0
    beside = None
    if why and last in around[-2]:
        place, row = around[-2].index(last), around[-2]
        beside = {"place": place + 1, "of": len(row), "before": [*path[:-1], row[place - 1]] if place else None,
                  "after": [*path[:-1], row[place + 1]] if place + 1 < len(row) else None}
    shown = names_here[page * most:(page + 1) * most]
    return {"all": len(places.rows), "steps": steps, "here": places.show(last, path) if path else None, "beside": beside,
            "items": [places.show(name, path_of(name), why.get(name, "")) for name in shown],
            "page": page, "first": page * most + 1, "of": len(names_here), "more": (page + 1) * most < len(names_here)}
