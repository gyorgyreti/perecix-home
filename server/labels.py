"""Tags and channel names: an admin's words on the devices (central only).

A tag is a free word that groups devices across controllers: a place ("Living room"), an occasion ("Christmas"), a
situation ("Empty house"). A device has any number of them; a multi-channel device has them per channel.
"""

MAX_TAGS, MAX_TAG_LENGTH = 20, 40


def clean_tags(tags):
    """Free words for grouping ("Living room", "Christmas", "Empty house"): trimmed, 1–40 characters, at most 20, the same
    word once whatever its case (the first spelling stays)."""
    if not isinstance(tags, list) or len(tags) > MAX_TAGS:
        raise ValueError("Invalid tags")
    kept, seen = [], set()
    for tag in tags:
        if not isinstance(tag, str) or not 0 < len(tag.strip()) <= MAX_TAG_LENGTH or any(ord(char) < 32 for char in tag):
            raise ValueError("Invalid tag")
        tag = " ".join(tag.split())
        if tag.casefold() not in seen:
            seen.add(tag.casefold())
            kept.append(tag)
    return kept


MAX_ALIASES, MAX_ALIAS_LENGTH = 10, 40


def clean_aliases(aliases):
    """Other names a channel is called by in the assistant ("telly", "TV", "television"): the same rules as tags."""
    if not isinstance(aliases, list) or len(aliases) > MAX_ALIASES:
        raise ValueError("Invalid aliases")
    if any(not isinstance(alias, str) or len(alias.strip()) > MAX_ALIAS_LENGTH for alias in aliases):
        raise ValueError("Invalid alias")
    return clean_tags(aliases)


def apply_labels(device, labels):
    """An admin's channel names, tags and aliases onto a device's state: a channel-model device gets them on its
    channels, every device the union of its tags (`tags`, for filtering). `labels`: {channel: (name, tags[, aliases])}."""
    tags = []
    if isinstance(device.get("channels"), list):
        for channel in device["channels"]:
            name, channel_tags, *rest = labels.get(channel.get("index"), (None, []))
            if name:
                channel["name"] = name
            channel["tags"] = channel_tags
            if rest and rest[0]:
                channel["aliases"] = rest[0]
            tags += channel_tags
    else:
        _, tags, *rest = labels.get(1, (None, []))
        if rest and rest[0]:
            device["aliases"] = rest[0]
    seen = set()
    device["tags"] = [tag for tag in tags if not (tag.casefold() in seen or seen.add(tag.casefold()))]
