# Dropshipping product research

`/find-products` is the master (`.claude/skills/find-products/SKILL.md`). Its subagents are in `.claude/agents/`. All of them work through `uv run dropship <command>`; `--help` lists the commands. One run is one folder in `data/runs/`.

## What keeps the workbook trustworthy

- **Agents decide, scripts carry the numbers.** `decisions.py` refuses any price, sales figure or link in an agent's file, its free text included, and wants a decision for every item. Keep both. The one exception is the platform register: there the platform-scout writes charges and sources from the pages it read.
- **Scouts see the multiple before they keep a product.** Without `dropship stock` they kept items that cost as much at the supplier as on Daraz. The automatic hints only compare wording, so some name another kind of item.
- **A formula has a Python twin.** `workbook.py` stores each formula with the value that `rows.py`, `vendors.py` or `pricing.py` worked out. Change both together: `tests/test_workbook.py` recalculates every cell in LibreOffice and compares.
- **Column headers in Vendor Prices are an interface.** `typed_prices` finds the prices the owner typed into earlier workbooks by header name. Rename one and those prices are lost.
- **Public prices only.** Read what a site offers to everybody: what its page shows without an account, or a product list that it documents, as Nittoz does. A price behind a login comes from the owner, who types it into the workbook.
- **This repository is public.** What the tool collects, the platform register (`data/platforms.json`) and the owner's answers (`config/robots.toml`) stay out of it. Complaints about a company are reviews that nobody has checked, so examples and tests use invented names and listings.
- **The owner decides where terms and robots.txt disagree.** Daraz and BBazar let robots in through robots.txt and exclude them in their terms of use. `robots.py` holds the question, `web.py` checks the answer before every request, and a list saved before a "no" is not used either. Leave `config/robots.toml` to the owner. Before you add a site, read its robots.txt and its terms.
- **Only `start` reads the suppliers.** Every later command uses the lists it saved, so all agents of a run compare the same prices. A platform that failed at the start stays out of that run.
- **A refusal is an answer.** `web.py` leaves a site alone for 12 hours after it refuses. It asks Daraz at most once every 3 seconds, and lists are kept for a day.
- **Amazon.in is never contacted.** Its robots.txt asks Claude's agents to stay away. `amazon.py` reads pages the user saved.
- Daraz's sold figure means units this month only with `sort=order`. In any other order it means units since listing. `daraz.py` checks the label.

## Checks

`uv run pytest` runs everything offline in about 15 seconds. The tests that recalculate the workbook need LibreOffice and are skipped without it. After a change to a site reader, also run `uv run dropship start kitchen` once, if the owner has allowed Daraz and BBazar.
