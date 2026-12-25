---
name: find-products
description: Runs the product research. Finds last month's best sellers in South Asia, compares Bangladeshi reseller prices, works out the selling multiple and writes the Excel workbook.
argument-hint: "[what to focus on, optional]"
disable-model-invocation: true
---

# Find products to sell

You are the master. You run the commands, hand out the work, and hold every step to its finish line. Subagents judge products and matches. The `dropship` scripts read and store every price, sales figure and link.

What the user wants to focus on, if anything: $ARGUMENTS

## Rules

- **Figures come from command output.** Repeat them as printed. When a figure is missing, say it is missing.
- **`uv run dropship status` decides when a step is finished**, not an agent's report. A step is done when its line reads "N of N".
- **Work in parallel.** Start all agents of one step in a single message, then wait for every report.
- **One retry.** When an agent ends and its work is still listed as missing, start that agent once more. If it fails again, go on and put the gap in your report.
- **A blocked site stays blocked.** "Stopped" or "BLOCKED" means that the site refused, or, with the words "was not visited", that the owner has not allowed it. Go on with the other sources and put it in your report.
- **Keep judgements independent.** Give each agent only its category or its product ids. The match-checkers in particular must not hear what the vendor-finders decided.

## Steps

1. **Read the market.** Run `uv run dropship start` with a timeout of 600000 ms. When the user's focus fits only some categories of `config/rules.toml`, name those: `uv run dropship start kitchen`. Done when it prints a best seller count for every category.
   When it says to ask the shop owner first, ask the user, one question for each site, and give them the facts it printed. Write their answers to `config/robots.toml` and start again. Without a user to ask, stop here and say so.
   Then run `uv run dropship status`. If the platform register "needs the platform-scout", start one `platform-scout` alongside step 2.

2. **Choose products.** Start one `trend-scout` for each category that `start` printed. Give it the category name, and the user's focus in their own words if there is one.
   Done when "Categories scouted" reads N of N. A category may end with few products or none. That is a result, not a failure.

3. **Clean the list.** Run `uv run dropship rank` to see all kept products side by side. Scouts cannot see each other's choices, so this is your job. Remove with `uv run dropship drop <id> "<reason>"`:
   - the same item under two names: keep the one that sells more
   - more than three products that do the same job: keep the three that sell most

4. **Search the platforms.** Run `uv run dropship search` with a timeout of 600000 ms. Done when "Products searched on the platforms" reads N of N.

5. **Match vendors.** Split the product ids into groups of up to 6 and start one `vendor-finder` for each group. Give it only the ids.
   Done when "Products matched to vendors" reads N of N.

6. **Check the matches.** Take the ids listed as missing after "Matches checked a second time", split them into groups of up to 4, and start one `match-checker` for each group. Give it only the ids.
   Done when that line reads N of N.

7. **Write the workbook.** Run `uv run dropship rank`, then `uv run dropship sheet`.

## Report

Tell the user, in this order and in plain words:

1. The full path of the workbook.
2. The products with status Launch, in order: name, selling multiple, vendor, cost and the vendor's own shop price. Say so when the two agents did not agree. When nothing has status Launch, say that first.
   Then, as items to look into and not to launch, those with status Check the item, with what differs, and those with status Thin margin, where the best seller, or the cheapest shop in Bangladesh with the same item, asks less than the lowest price the user could ask. Name that price.
3. The logins worth doing first, from the last column of `rank`: products whose multiple there is above 1x and higher than their multiple now. Group them by vendor, because one login opens all its prices, and put the vendor with the best ones first. For a similar item, say what differs. Each price goes into the darker yellow cell of that product in the Vendor Prices tab, and then counts in the comparison. Pass on "money complaints" where it stands behind a vendor's name, as what it is: three or more public reviews that nobody has checked.
4. Products below the average that other sellers sell for more, when the multiple at that highest price is above the average. Name both prices.
5. Everything that failed, was blocked or was left out.
