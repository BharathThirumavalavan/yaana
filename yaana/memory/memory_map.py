import json
from collections import Counter
from collections.abc import Iterable

from yaana.memory import store

# how many memories fit at once, and the places they can take, as columns and rows
WIDE, NARROW = (25, 6, 5), (12, 3, 5)
TOPIC, PROJECT = "topic:", "project:"
# what the second end of a link is to the first, and the first to the second
KINDS_OF_LINK = {"project": ("Its project", ""), "topic": ("Shared topic", ""), "replaced": ("Newer, replaced this one", "Older, replaced by this one"),
                 "word": ("Uses this word", "Your word, used here")}


# what the user marked wrong is not on the map
def memories_of(rows: list[dict], names: dict[str, str]) -> dict[str, dict]:
    abouts = {"preference": "About you", "word": "Your words"}
    return {row["id"]: {"label": f"“{row['word']}”: {row['text']}" if row["word"] else row["text"], "about": abouts.get(row["kind"]) or names.get(row["project"], ""),
                        "last": row["last"], "visits": row["chats"], "word": row["word"], "project": row["project"], "topics": row["topics"],
                        "replaced_by": row["replaced_by"], "learning": not row["used"], "past": row["past"], "place": place}
            for place, row in enumerate(rows) if row["answer"] != "wrong"}


def uses(text: str, word: str) -> bool:
    looked_for, words = store.meaning_words(word), store.meaning_words(text)
    return bool(looked_for) and any(words[place:place + len(looked_for)] == looked_for for place in range(len(words)))


# "logs" and "log" are one topic
def topic_id(topic: str) -> str:
    return TOPIC + " ".join(store.meaning_words(topic) or store.plain_words(topic))


# every link is something that is stored: the project, a topic, what replaced it, or a word that is used in it
def add_links(memories: dict[str, dict], names: dict[str, str]) -> list[tuple[str, str, str]]:
    links, topics, projects = [], {}, Counter(memory["project"] for memory in memories.values() if memory["project"])
    for name, memory in list(memories.items()):
        for topic in memory["topics"]:
            topics.setdefault(topic_id(topic), (topic, {}))[1][name] = True
        if memory["project"]:
            links.append((name, PROJECT + memory["project"], "project"))
        if memory["replaced_by"] in memories:
            links.append((name, memory["replaced_by"], "replaced"))
        if memory["word"] and not memory["past"]:
            links += [(name, other, "word") for other, fact in memories.items() if fact["project"] and uses(fact["label"], memory["word"])]
    for key, members in projects.items():
        memories[PROJECT + key] = hub(names.get(key, key), "Project", members)
    for name, (label, members) in topics.items():
        if len(members) > 1:
            memories[name] = hub(label, "Topic", len(members))
            links += [(member, name, "topic") for member in members]
    return links


def hub(label: str, about: str, members: int) -> dict:
    return {"label": label, "about": about, "last": "", "visits": members, "learning": False, "past": False, "place": 0}


def is_hub(name: str) -> bool:
    return name.startswith((TOPIC, PROJECT))


def by_importance(memories: dict[str, dict], names: Iterable[str]) -> list[str]:
    newest = sorted(names, key=lambda name: (memories[name]["last"], memories[name]["place"], name), reverse=True)
    return sorted(newest, key=lambda name: (not is_hub(name), memories[name]["past"], memories[name]["learning"]))


# what is known and recent, then what is still being learned, each with the project and topics it belongs to
def start_view(memories: dict[str, dict], near: dict[str, set[str]], most: int) -> list[str]:
    shown = {}
    for name in by_importance(memories, (name for name in memories if not is_hub(name) and not memories[name]["past"])):
        together = [name, *sorted(other for other in near[name] if is_hub(other) and other not in shown)]
        if len(shown) + len(together) <= most:
            shown.update(dict.fromkeys(together))
    return list(shown)


def surroundings(memories: dict[str, dict], near: dict[str, set[str]], picked: str, most: int) -> list[str]:
    shown = dict.fromkeys([picked, *by_importance(memories, near[picked])[:most - 1]])
    for name in list(shown)[1:]:
        shown.update(dict.fromkeys(by_importance(memories, near[name] - shown.keys())[:most - len(shown)]))
    return list(shown)


# "kept" holds the places given before. Only a newcomer looks for a free one, close to what it is connected to
def places_for(shown: list[str], near: dict[str, set[str]], kept: dict[str, int], columns: int, rows: int) -> dict[str, int]:
    places = {}
    for name in shown:
        if kept.get(name) in range(columns * rows) and kept[name] not in places.values():
            places[name] = kept[name]

    def distance(one: int, other: int) -> int:
        return (one % columns - other % columns) ** 2 + (one // columns - other // columns) ** 2

    for name in sorted((name for name in shown if name not in places), key=lambda name: not is_hub(name)):
        free = [place for place in range(columns * rows) if place not in places.values()]
        friends = [places[other] for other in near[name] if other in places]
        others = list(places.values()) or [(rows // 2) * columns + columns // 2]
        if friends:
            places[name] = min(free, key=lambda place: (sum(distance(place, friend) for friend in friends), place))
        else:
            places[name] = max(free, key=lambda place: (min(distance(place, other) for other in others), -place))
    return places


# a map file that cannot be used only costs the old places, so it is made again
def kept_places() -> dict:
    try:
        kept = json.loads((store.home() / "map.json").read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return {}
    return {size: places for size, places in kept.items() if isinstance(places, dict)} if isinstance(kept, dict) else {}


def node(name: str, memory: dict, connected: int, place: int, columns: int, rows: int) -> dict:
    kind = "source" if is_hub(name) else "new" if memory["learning"] else "thought"
    # small fixed steps to the side keep the map from looking like a table
    aside, down = (place * 7 % 5 - 2) * 0.03, (place * 11 % 5 - 2) * 0.02
    return {"id": name, "label": memory["label"], "kind": kind, "connections": connected, "size": min(32, 12 + 2 * memory["visits"]),
            "x": round((place % columns + 0.5 + aside) / columns * 100, 2), "y": round((place // columns + 0.38 + down) / rows * 100, 2)}


def draw(stored: list[dict], names: dict[str, str], picked: str | None, narrow: bool) -> dict:
    most, columns, rows = NARROW if narrow else WIDE
    memories = memories_of(stored, names)
    links = add_links(memories, names)
    near = {name: set() for name in memories}
    for one, other, _ in links:
        near[one].add(other)
        near[other].add(one)
    start = start_view(memories, near, most)
    size = "narrow" if narrow else "wide"
    places = {}
    if start:
        with store.one_at_a_time():
            kept = kept_places()
            places = places_for(start, near, kept.get(size, {}), columns, rows)
            if places != kept.get(size):
                store.write(store.home() / "map.json", {**kept, size: places})
    picked = picked if picked in memories else None
    shown = start
    if picked and not {picked, *near[picked]} <= set(start):
        shown = surroundings(memories, near, picked, most)
        places = places_for(shown, near, places, columns, rows)
    return {"nodes": [node(name, memories[name], len(near[name]), places[name], columns, rows) for name in shown],
            "links": [[one, other] for one, other, _ in links if one in shown and other in shown],
            "picked": picked and {"id": picked, "label": memories[picked]["label"], "about": memories[picked]["about"]},
            "connections": connections(memories, links, picked) if picked else [],
            "is_start": shown is start, "all": sum(not is_hub(name) for name in memories)}


def connections(memories: dict[str, dict], links: list[tuple[str, str, str]], picked: str) -> list[dict]:
    why = {other if one == picked else one: KINDS_OF_LINK[kind][one != picked] for one, other, kind in links if picked in (one, other)}
    if is_hub(picked):
        why = {name: f"Said on {memories[name]['last']}" if picked.startswith(PROJECT) else memories[name]["about"] for name in why}
    return [{"id": name, "title": memories[name]["label"], "detail": why[name], "learning": memories[name]["learning"]}
            for name in by_importance(memories, why)]
