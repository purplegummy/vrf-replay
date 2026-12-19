"""Download only static Haven sample art and catalogs. No replay data is sent."""

import json
from pathlib import Path
from urllib.request import urlopen

ROOT = Path("data/replays")
ROOT.mkdir(parents=True, exist_ok=True)


def download(name, url):
    if not url.startswith(("https://valorant-api.com/", "https://media.valorant-api.com/")):
        raise ValueError("Unexpected asset host")
    with urlopen(url, timeout=30) as response:
        data = response.read()
    (ROOT / name).write_bytes(data)
    if name.endswith(".json"):
        return json.loads(data)["data"]


maps = download("maps.json", "https://valorant-api.com/v1/maps")
download("Haven.png", next(m["displayIcon"] for m in maps if m["displayName"] == "Haven"))
agents = download("agents.json", "https://valorant-api.com/v1/agents?isPlayableCharacter=true")
for name in "Cypher Omen Sova Phoenix Chamber Neon Clove Reyna Jett".split():
    download(name + ".png", next(a["displayIcon"] for a in agents if a["displayName"] == name))
