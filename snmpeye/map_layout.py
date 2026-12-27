"""The hand-made part of the network map: where devices sit, and links that LLDP cannot see."""

from __future__ import annotations

KEY = "map_layout"
MAX_POSITIONS = 1000
MAX_LINKS = 500
EMPTY = {"positions": {}, "links": []}


def _name(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > 128:
        raise ValueError(f"{field}: must be a name of 1-128 characters")
    return value.strip()


def validate(data: object) -> dict:
    """Check a layout sent by the browser and return a clean copy. Raises ValueError."""
    if not isinstance(data, dict):
        raise ValueError("request: send positions and links")
    positions, links = data.get("positions", {}), data.get("links", [])
    if not isinstance(positions, dict) or len(positions) > MAX_POSITIONS:
        raise ValueError(f"positions: must be an object with at most {MAX_POSITIONS} names")
    if not isinstance(links, list) or len(links) > MAX_LINKS:
        raise ValueError(f"links: must be a list with at most {MAX_LINKS} links")
    clean = {}
    for name, point in positions.items():
        if (not isinstance(point, list) or len(point) != 2
                or any(isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= 1000 for v in point)):
            raise ValueError(f"positions: {name!r} must be [x, y] with values from 0 to 1000")
        clean[_name(name, "positions")] = [round(v, 1) for v in point]
    clean_links = []
    for link in links:
        if not isinstance(link, dict):
            raise ValueError("links: each link needs from and to")
        a, b = _name(link.get("from"), "links.from"), _name(link.get("to"), "links.to")
        if a == b:
            raise ValueError("links: a link needs two different ends")
        clean_links.append({"from": a, "to": b, "label": str(link.get("label", "")).strip()[:40]})
    return {"positions": clean, "links": clean_links}


def add_links(graph: dict, links: list[dict]) -> dict:
    """Add the hand-made links (and any end that is not a device) to a topology graph."""
    names = {n["name"] for n in graph["nodes"]}
    for link in links:
        for end in (link["from"], link["to"]):
            if end not in names:
                names.add(end)
                graph["nodes"].append({"name": end, "up": None})
        graph["edges"].append({"from": link["from"], "from_port": "", "to": link["to"], "to_port": "",
                               "label": link["label"], "manual": True})
    return graph
