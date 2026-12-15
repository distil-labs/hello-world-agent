Held-out score: 86/86 calls

# tools.py for the Alder Lane support agent: summary

Playbook: `playbooks/compose-tools-py.md` of the distil-cli skill. No run log exists, so the two approvals are recorded here.

## Inputs

- Tools: the 10 tools of `dataset/job_description.json` (identical to `agent-definition/tool_schemas.json`).
- Documents: `agent-definition/tools.py` (production tools, each one HTTP request to the store's API; the server is not readable), `agent-definition/system_prompt.md`, `store-records-example.json` (the format of every scenario's `initial_state`, from the user).
- Traces: `dataset/traces.jsonl`, 100 records, `openai_messages`, 100 conversations after merging chains. Step 2 held out 20 (`held-out.jsonl`, random seed 20260316) and kept 80 for replay (`replay.jsonl`, 321 tool calls).
- Seed conversations: none (the Dataset has no `train.jsonl` or `test.jsonl`). Seed conversations that step 2 left out: 0.

## Approval 1: the plan (step 4)

Presented: the inventory of the 10 tools with the recorded result shapes, the state (the export format plus per-order returns/exchanges/refunds lists), the error style (`{"error": ...}` returned, from find_customer's recorded error and the production docstring), and proposals 4a-4f and 5g-5i.

The user's answers (store owner):

State and records
- The export also has three store-wide top-level lists, `returns`, `exchanges` and `refunds` (empty in the example, so left out). Each record carries its `order_id`. A scenario can set them. get_order shows the ones of that order. New ids count over the whole store: next return R-(3001 + number of returns in the store); the same for E-4001 and F-5001. Keep the lists at the top level, not inside the orders.
- Missing order fields default as proposed; a missing status means "processing", a missing item_id is "<order_id>-<position>", final_sale defaults to false, prices are floats.

Matching
- Emails match after trimming spaces, ignoring case.
- Order, customer, product, item and SKU ids match after trimming spaces, ignoring case. Answers always use the stored id.

Errors (point 3)
- Approved: a refused call returns {"error": "<message>"} and changes nothing.
- Unknown ids: "Unknown order <id as given>.", "Unknown customer <id as given>.", "Unknown product <id as given>.", "Unknown SKU <sku as given>.".
- Bad arguments are refused with a message that names the argument and its allowed values. Return and exchange reasons: unwanted, wrong_size, damaged, wrong_item. Refund reasons: damaged, wrong_item, late_delivery. Refund methods: original_payment, store_credit.

What the API refuses (point 4)
- a. Correct: address change and cancellation only for processing or packed orders.
- b. Correct: returns and exchanges only for delivered orders, never an item not in the order. A return also refuses an empty or non-list item_ids, and an item listed twice.
- c. Correct, including another product's SKU being accepted.
- d. Wrong. issue_refund refuses: an amount that is not a positive number (the API accepts "$10" as 10, and rounds to cents); an amount above what is left to refund on the order (item prices minus all refunds so far on that order); with an item_id, an amount above that item's price.
- e. Correct in effect: track_shipment refuses any order that is not shipped or delivered.
- f. Wrong. An item that already has a return, an exchange or a refund is closed: a new return, exchange or item refund of it is refused, with a message that names the earlier record's id.

Other points (5)
- g. Yes, an exchange lowers the new SKU's stock by 1.
- h. Wrong. A cancellation also records a refund of everything left to refund on the order, reason "cancelled", item_id null, and returns that amount as refunded_amount.
- i. Approved: get_order returns only the keys the traces show.

## Approval 2: the gaps (step 7)

Presented after the first replay: 319/321 replay calls matched; the 2 that differed (late refunds on A-1111 and A-1121 in replay conversations 4 and 5) had order items without a price, because those conversations show the orders only through list_orders; with prices from the user's export both match. 31 checks of the approval 1 rules passed (`rule_checks.py`, `rule-checks-output.txt`).

The user's decisions:

1. An item without a price counts as 0.00, as the API does. Do not reject the scenario. (Scenario writers always give prices.)
2. Approved: keep the error texts that I wrote (the API's exact texts are not at hand).
3. Correct: "left to refund" subtracts only the refunds list, the cancellation's refund included; a return's refund_amount is not subtracted.
4. Correct: a new return, exchange or refund record is stored as the tool returns it (with order_id and label), and get_order shows it unchanged.
5. Wrong order of checks. The API checks: an unknown order first, then the order's status, then the argument values (reason, refund method, item_ids, amount), then the items, then the amounts. For a refund with an item_id: the amount left on the order first, then the item (unknown, then already closed), then the item's price.
6. Wrong for the address: street, city and postal_code given as numbers are converted to text and stored, not refused; the postal code is always stored as a string. Correct for ids: a number given as an id is treated as text.
7. Correct: an amount is rounded to cents before the checks; an item refund must fit both the item's price and what is left on the order.
8. Correct: a return or exchange does not change the order's status; an exchange to a dearer product charges nothing.
9. Correct: track_shipment on a shipped or delivered order without a tracking record returns carrier and last_scan as null.
10. Correct: list_orders lists every order of the customer, cancelled ones included, in record order.
11. Correct: the state holds no date.

## Replay after approval 2 (step 6)

`python3 -S replay.py replay.jsonl initial-states`: 319/321 calls match (`replay-output.txt`). The 2 that differ are late-delivery refunds in replay conversations 4 (A-1111) and 5 (A-1121): those conversations show the orders only through list_orders, without item prices, so under decision 1 the items count as 0.00 and tools.py refuses the refund ("above what is left to refund ... (0.00)"). With the prices from the user's export filled in, both match (321/321). The difference comes from the initial state, not from tools.py. `rule_checks.py` runs 51 calls that test the approved rules on the user's export, failed calls after successful ones included: all pass (`rule-checks-output.txt`).

## Held-out score (step 8)

`python3 -S score_held_out.py held-out.jsonl initial-states held-out-score.txt`, 20 held-out conversations, initial states built from each conversation alone (`build_initial_states.py`).

| Tool | Matched |
|---|---|
| cancel_order | 1/1 |
| check_stock | 1/1 |
| create_return | 11/11 |
| find_customer | 28/28 |
| get_order | 23/23 |
| issue_refund | 3/3 |
| list_orders | 14/14 |
| track_shipment | 2/2 |
| update_shipping_address | 3/3 |
| create_exchange | no held-out call (0/0) |

Held-out calls that differ: none.

The held-out traces hold no create_exchange call and no refusal other than find_customer's "No customer has this email.". The score therefore does not test the exchange tool or the refusal rules and texts of approvals 1 and 2. Those rest on the user's answers and on `rule_checks.py`.

## Assumptions, with their source and the user's decision

| # | Assumption | Source | Decision |
|---|---|---|---|
| 1 | Every refusal is returned as `{"error": "<message>"}` and changes nothing | find_customer's recorded error; production tools.py docstring | approved (approval 1) |
| 2 | State = the export format (customers, products, orders keyed by id) plus store-wide `returns`, `exchanges`, `refunds` lists | user (approval 1) | user's correction (the lists are top-level, not per order) |
| 3 | New ids: R-(3001 + returns in store), E-(4001 + exchanges), F-(5001 + refunds) | traces (R-3001, E-4001, F-5001, F-5002) | user's correction (count over the whole store) |
| 4 | Order defaults: status "processing", delivered_on/tracking null, items []; item_id "<order_id>-<position>", final_sale false, price 0.0, prices as floats | user | approvals 1 and 2 |
| 5 | Emails and ids match after trimming spaces, ignoring case; answers use the stored id | user | approval 1 |
| 6 | Result shapes, key order and number format as recorded (amounts as floats, label "sent by email", refund_method "original_payment" for refunds and cancellations) | traces | replay matches |
| 7 | Amounts: return = sum of the items' prices; cancellation = what is left to refund, recorded as a refund with reason "cancelled" and item_id null | traces; user | approval 1 (5h corrected by the user) |
| 8 | The API checks no store rule; it refuses only: address change / cancel unless processing or packed; return / exchange unless delivered; unknown or closed item; item listed twice; empty or non-list item_ids; unknown or out-of-stock SKU; refund amount not positive, above what is left on the order, or above the item's price; tracking unless shipped or delivered | user; production docstrings; trace with a duplicate $10 refund | approval 1 (4d and 4f corrected by the user) |
| 9 | An exchange lowers the new SKU's stock by 1 and accepts a SKU of another product, at no charge | user | approvals 1 and 2 |
| 10 | Error texts: "No customer has this email." (recorded), "Unknown order/customer/product/SKU <as given>." (user), all others written by me (listed in approval 2) | traces; user; me | approved (approval 2) |
| 11 | "Left to refund" = item prices minus the refunds list only (a return's refund_amount is not subtracted) | user | approval 2 |
| 12 | Order of checks: unknown order, status, argument values, items, amounts; a refund with item_id checks the order remainder, then the item (unknown, closed), then the item's price | user | approval 2 (my first order was corrected) |
| 13 | create_exchange checks the SKU (unknown, then stock) after the item checks | my reading of decision 12: the SKU is the new item | not asked separately |
| 14 | street, city and postal_code given as numbers are stored as text (`str()`); numeric ids are treated as text | user; production tools.py (`str()` in the URL) | approval 2 (my refusal was corrected) |
| 15 | Amounts are rounded to cents before the checks and accept text such as "$10" | user | approvals 1 and 2 |
| 16 | Returns and exchanges leave the order status unchanged | me | approval 2 |
| 17 | track_shipment on a shipped/delivered order without tracking returns carrier and last_scan as null | me | approval 2 |
| 18 | list_orders lists every order of the customer, cancelled included, in record order | traces | approval 2 |
| 19 | The state holds no date: no tool computes days | tool definitions | approval 2 |
| 20 | get_order returns only the keys the traces show; unknown order keys stay in the state | traces | approval 1 |

## Conflicts between the inputs

- System prompt "the tools carry out any request" against refusals in the production docstrings ("an order that has not shipped", "a delivered order"). Decision: the API refuses only impossible actions (assumption 8); store rules stay the model's job.
- `store-records-example.json` has no returns/exchanges/refunds lists, while get_order returns them. Decision: the export has them as top-level lists, left out when empty (assumption 2).

## Changes to tools.py after the score

None. tools.py was not changed after `held-out.jsonl` was opened.

## Seed conversations left out by step 2

0 (the Dataset has no seed conversations).

## Files

`tools.py`; `inventory.py` + `inventory-output.txt` (step 1); `hold_out.py` + `hold-out-output.txt`, `held-out.jsonl`, `replay.jsonl`, `seeds.jsonl` (step 2); `build_initial_states.py`, `initial-states/`, `replay.py`, `replay-output.txt`, `rule_checks.py`, `rule-checks-output.txt` (step 6); `score_held_out.py`, `held-out-score.txt` (step 8). Step 9 (upload) was not run, by the request. The repo keeps only `tools.py` and this summary. The inputs are in the repo as `../traces.jsonl` (here `dataset/traces.jsonl`) and `../store-records-example.json`.
