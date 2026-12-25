# Is it the same product?

Judge every listing against the best seller, by the picture first, then the title, then the price.

| Match | When |
|---|---|
| **Exact** | A customer who ordered from the best seller's photo would accept this one. Same type, same parts (display, whisks, nozzles), same way of working, same size or capacity, same power source, same number of pieces. Colour and the seller's logo may differ. |
| **Similar** | It does the same job, but the customer would notice a difference in size, capacity, material, power, pieces or model. |
| **Different** | Another product, a spare part or an accessory, or it only shares words. |

- **Write what differs.** For Similar, `note` states both sides: "100 ml, the best seller is 200 ml". The reference video skipped this: its first choice showed a multiple of 7.0, but it compared a 200 ml spray with a 100 ml one. Like for like it is 3.5. Keep prices out of the note, because the workbook adds them itself.
- **More than double or less than half** the size, capacity or number of pieces is Different: a 5.5 litre pot is no rival of a 1.8 litre one.
- **Unsure between two? Take the lower one.** A wrong Exact costs money, a wrong Similar costs one more look.
- **No size given on one side** is a difference when size sets the price, such as litres, watts, mAh or pieces. Call it Similar and write "size not stated".
- **Let a very low price warn you.** Below a third of the best seller's shop price it is often a smaller size or fewer pieces, so look again before you choose Exact. A reseller price close to the shop price, or above it, is common in Bangladesh and says nothing about the match.
- **No picture to look at?** Exact only when the title names the same model, or gives every detail that matters.
- **A shop's title can be wrong.** When the picture shows another item than the title, go by the picture.

Decisions are a JSON list with one object for every listing id:

```json
[
  {"id": "nittoz-1694", "match": "Exact"},
  {"id": "shopbase-1617", "match": "Similar", "note": "8.5 inch, the best seller is 12 inch"},
  {"id": "mohasagor-9929", "match": "Different"}
]
```
