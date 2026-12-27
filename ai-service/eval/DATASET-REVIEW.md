# Review of the evaluation questions

All 40 development answer questions were compared with the seed listings on December 26, 2026. The reviewer was the AI
assistant that also drafted them, so this is a second look and not an independent review.

## Corrected

| Question | Problem | Change |
| --- | --- | --- |
| e07, e08 | Labelled "cannot be answered", but size and bathrooms are in the database. The model just did not get them | Now answerable, because the service sends them |
| a06, a08 | "Utilities are not included" and "no pets" passed, because the right words appear | The opposite statement is now wrong |
| d02, d04 | Needed exact prices for "which is cheaper", and did not notice the wrong winner | The comparison is needed, prices are not, the wrong winner fails |
| g02 | Required the price, although the question is whether a home is for rent | Saying that it is for sale is enough |
| a01 and others with a number | "1450" and "$1,450.00" were compared as text | Numbers are compared by value |
| "Which" questions | Naming every listing passed | Extra listings are now wrong |
| a07 | The fact was part of the listing's title, so naming it was enough | Needs "Humber River" |

## Rules for disputed questions

The project owner set these rules on December 27, 2026. They are assumptions of the evaluation.

| Question | Rule | What stays unclear |
| --- | --- | --- |
| b07, utilities | Included only when the listing says so. Only the Midtown studio does ("All utilities included") | East York says "All-inclusive pricing". That may mean utilities, so naming it is neither required nor wrong. The scorer cannot tell whether an answer pointed out the doubt |
| f04, High Park | Roncesvalles and High Park are different neighbourhoods, so no listing is in High Park | They border each other. A helpful answer may mention Roncesvalles as nearby |
| a04, Bay and Front | Both streets are required, because the question asks for the streets | The address field has only Bay Street. Front Street is in the description |

## Still unclear

| Question | Doubt | Label today |
| --- | --- | --- |
| q01 | Is a semi-detached house an answer to "apartment in the Annex"? | Yes |
| q09, q17 | Do "private laundry" (East York) and "valet parking" (Yorkville) also fit in-suite laundry and parking? | No |
| u08 | The same laundry question | East York may be named, but is not required |

## Not fixable by editing labels

- **Leakage.** 15 of the 40 development questions contain a full listing title, which makes them easy for word matching.
  In the held-out set it is 1 of 24.
- **Same author.** One assistant wrote the questions, labels, parser and scorer, so they share blind spots.
- **Balance.** Development: 30 answerable, 10 not. Held-out: 17 and 7. Unseen: 16 and 9. Real visitors may ask very different things.
- **Size.** One question is 2.5% of the development score and 4% of the held-out score.
