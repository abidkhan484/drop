"""Some sites let robots in through robots.txt but exclude them in their terms of use.

Whether this workflow reads those sites is for each shop owner to decide. The answers stand in
config/robots.toml, which stays on the owner's computer and out of the repository. Until they are
given, web.py does not visit these sites.
"""

import tomllib
from pathlib import Path

ANSWERS = Path("config/robots.toml")
# name in that file: (name to show, hosts)
SITES = {
    "daraz": ("Daraz", ("daraz.com.bd", "daraz.pk", "daraz.lk", "daraz.com.np", "slatic.net")),
    "bbazar": ("BBazar", ("bbazar.com.bd",)),
}
AMAZON = ("amazon.in", "amazon.com", "media-amazon.com", "ssl-images-amazon.com")
QUESTION = """Ask the shop owner first, once for each site. Only they can answer this.
The terms of use of Daraz and BBazar exclude robots and the collecting of their prices. Their robots.txt lets robots in.
- Daraz is where all monthly best sellers come from. Without it, only Amazon pages that the owner saved are read.
- BBazar adds the shop prices of one more reseller platform.
The scripts read public pages slowly and stop when a site refuses. The site may still block the owner's connection or account.
Write "yes" or "no" for daraz and for bbazar to config/robots.toml, one line each, such as daraz = "no". Then start again."""


class BadAnswers(Exception):
    """The file with the owner's answers cannot be understood."""


def answers() -> dict[str, str]:
    """What the owner said about each site, or "undecided" as long as there is no answer."""
    try:
        given = tomllib.loads(ANSWERS.read_text()) if ANSWERS.exists() else {}
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise BadAnswers(f"{ANSWERS} cannot be read: {error}") from None
    if set(given) - set(SITES) or not all(answer in ("yes", "no") for answer in given.values()):
        raise BadAnswers(f'{ANSWERS} must say "yes" or "no" for {" and ".join(SITES)}, one line each, such as daraz = "no"')
    return {site: given.get(site, "undecided") for site in SITES}


def may_use(saved: Path) -> bool:
    """False for a saved list of a site that the owner has not allowed: a "no" also counts for what was read before it.
    The name of the file starts with the site's name in SITES."""
    site = saved.stem.split("-")[0]
    return site not in SITES or answers()[site] == "yes"


def closed(host: str) -> str | None:
    """Why a host may not be visited, or None when it may."""

    def one_of(hosts: tuple[str, ...]) -> bool:
        return any(host == h or host.endswith(f".{h}") for h in hosts)

    if one_of(AMAZON):
        return "Amazon was not visited: the robots.txt of Amazon.in asks AI agents to stay away"
    for site, (name, hosts) in SITES.items():
        if one_of(hosts) and answers()[site] != "yes":
            return f"{name} was not visited: its terms of use exclude robots, and the owner has not allowed it in config/robots.toml"
    return None
