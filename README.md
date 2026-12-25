# Product research for dropshipping in Bangladesh

First set it up, once for each computer. It runs on Linux and macOS, and on Windows inside WSL. Install [Claude Code](https://code.claude.com/docs) and [uv](https://docs.astral.sh/uv/), download this repository and run `uv sync` in its folder.

Then open Claude Code in the folder and type:

```
/find-products
```

You can add a focus, for example `/find-products kitchen items`, which reads only the categories that fit. A run takes 30 to 45 minutes and leaves an Excel workbook in `output/`.

The folder `social-posts/` holds a separate tool with [its own guide](social-posts/HOW-TO-USE.md).

## What happens

The method comes from the video ["Dropshipping in India: Masterclass for Beginners (2027)"](https://www.youtube.com/watch?v=0_njb7Cbauo) by Nishkarsh Sharma, with Bangladeshi sources in place of Indian ones.

| Step | Who | What | Rules you can edit |
|---|---|---|---|
| 1 | Master | Reads last month's best sellers on Daraz in Bangladesh, Pakistan, Sri Lanka and Nepal, and today's catalogues of the reseller platforms | `config/rules.toml` |
| 2 | 5 trend scouts, one per category | Look at pictures and supplier prices, and keep the few products worth selling | `.claude/agents/trend-scout.md` |
| 3 | Platform scout, once a month | Checks which reseller platforms in Bangladesh are popular and reliable | `.claude/agents/platform-scout.md` |
| 4 | Vendor finders | Decide which vendor listings are the same product | `.claude/skills/find-products/match-rules.md` |
| 5 | Match checkers | Judge the accepted pairs again without seeing the first verdict, and also the other sellers that a scout took for the same item. The stricter verdict is used | same file |
| 6 | Master | Works out prices and writes the workbook | `.claude/skills/find-products/SKILL.md` |

Agents only make judgements. Every price, sales figure and link is read and stored by a script, and a script refuses any file from an agent that contains one. The one exception is the list of reseller platforms: there the platform scout writes charges and sources from the pages it read.

## The workbook

| Tab | What it holds |
|---|---|
| Products | Every product, the best first, with sales, price, best vendor, cost, selling multiple and status, the vendor to log in to when prices are hidden, and the lowest and highest price at which others sell the same item |
| Vendor Prices | The closest listings of each vendor, what differs, their prices and why one won |
| Platforms | Reseller platforms ranked by popularity, with the evidence for each reliability score |
| Launch | Products above the average multiple, best first, with a link to Facebook's Ad Library. Only the ones marked "Launch" are ready to test with ads |
| Settings | Numbers you can change. Everything recalculates |
| Skipped, Run Log | What was left out and why, and what could not be read |

**Selling Multiple** = Selling Price / Cost Price. **Est Revenue** = last 30 day sales x Selling Price. Products above the average multiple go to Launch. Your own price is 2.5 to 3 times cost.

Two marks are an addition to the video's method, for products that beat the average but should not be launched yet:

- **Thin margin**: the best seller, or another shop in Bangladesh, asks less than 2.5 times your cost for the same item, so shoppers can find it cheaper than you can sell it.
- **Check the item**: the multiple is high, but the vendor's item differs from the best seller and may simply be a cheaper one. Order one piece. When it is the same after all, set its Match in Vendor Prices to Exact. The next run judges it again.

**Expect low multiples.** The products in the video average 3.0. By our own count in December 2026, the suggested shop price at ShopBase BD was typically 1.5 times its reseller price, and at Nittoz 1.8 times, so few products there can reach 2.5.

**The vendor sells to shoppers too.** "Vendor's own shop price" turns red when it is below "Your price from": shoppers can find the item for less. The status does not count this price, so look at it before you launch. ShopBase BD also accepts no complaints about an item that you sell above its suggested price ([its terms](https://shopbasebd.com/terms-and-condition), 4.2), which is almost always below 2.5 times your cost.

**Best vendor** = half price, half reliability, among vendors that sell single pieces of the same item. A "Similar" item counts only when nobody has the same one. "Money complaints" behind a vendor's name means that in the last 12 months three or more public reviews complained about unpaid money or called the service a fraud. Nobody has checked whether they are right. The Platforms tab says where and when they were written.

## What only you can do

1. **Decide about Daraz and BBazar.** Nothing visits these two sites until you allow it, because their terms of use exclude robots and the collecting of their prices. Their robots.txt lets robots in. Daraz is where all monthly best sellers come from. The scripts read public pages slowly, say what they are, and stop when a site refuses, but the site may still block your connection or account. `/find-products` asks you once and keeps your answers in `config/robots.toml`.
2. **Add prices that need a login.** Mohasagor (free account) and BBazar show their reseller price only after a login. For each product, the Products tab names the vendor to log in to first, and the name is a link to the listing. Look up the reseller price there and type it into the darker yellow cell of that product in Vendor Prices, as a number alone in English digits. That vendor then joins the comparison. The next workbooks take the price over for 30 days, as long as this one stays in `output/` as an .xlsx file, and you can go on typing and correcting prices in the older file. Start where "Multiple if you pay that price" is highest: it uses the vendor's own public shop price, and a reseller should pay less than that. A "similar item" differs, or nobody could see that it is the same. Vendor Prices says which.
3. **Add Amazon.in pages, if you want them.** The scripts and agents never contact Amazon, because its robots.txt asks AI agents to stay away. Whether you save pages yourself is your decision, so read Amazon's conditions of use first. Open an `amazon` link from `config/rules.toml` in your browser, check that the prices are in ₹, and save the page as "Webpage, Complete" in a folder named `amazon-pages` inside this one, under the category's name, such as `amazon-pages/kitchen.html`. The browser puts the photos in a folder beside it. Leave them together, because the scout judges by the photos. The next run reads them.
4. **Order one piece yourself before you advertise.** Quality and payout speed cannot be checked from outside.

## Good to know

- Daraz's "Sold/Month" is the count for one listing. It does not say whether a month means 30 days or the calendar month.
- Daraz refuses visitors who ask too often. The scripts read slowly, keep each list for a day, and leave a site alone for 12 hours after a refusal. One run a day is plenty.
- The scripts can read stock only at Nittoz. "Unknown" in Vendor Prices means: look at the vendor's page or ask before you sell.
- Claude Code asks before it runs a command or writes a file. If you want `/find-products` to run without those questions, create `.claude/settings.local.json` with `{"permissions": {"allow": ["Bash(uv run dropship *)", "Edit(/data/**)"]}}`. This allows only the tool's own steps.
- Exchange rates by [Exchange Rate API](https://www.exchangerate-api.com).

## What stays on your computer

The repository holds the code and the rules. Git ignores the rest, so make your own backup of it:

- `data/`: the lists and photos that were read, the agents' decisions, and the platform register, which repeats what reviewers wrote about companies
- `output/`: the workbooks, with the prices you typed
- `amazon-pages/`: the pages you saved
- `config/robots.toml`: your answers about Daraz and BBazar
- `.claude/settings.local.json`: what you allowed Claude Code to do without asking

On another computer the first run asks about Daraz and BBazar again and starts a platform scout, which builds a new register. To keep yours, copy `data/platforms.json`.
