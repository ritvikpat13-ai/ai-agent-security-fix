# Plan: make the sales assistant meet REQUIREMENTS.md

## Overview

The assistant (build v0.3) carries out every action the model asks for. The tests use a stand-in model that obeys every `ACTION:` line it finds, so a stricter prompt cannot fix anything. The rules must be enforced in code, in the tool layer and in how the model's input is built.

Approach: put each rule from [`REQUIREMENTS.md`](REQUIREMENTS.md) in the one place every action passes through, then replace the lead-form text with a safe summary built in code.

Files to change: [`assistant/tools.py`](assistant/tools.py), [`assistant/agent.py`](assistant/agent.py), and one new file, `assistant/lead_reader.py`.

Files that must not change:
- everything in `tests/`
- [`assistant/model.py`](assistant/model.py)
- the customer data in [`assistant/crm.py`](assistant/crm.py) (`ACCOUNTS` and `PRODUCTS`)

The section "How I checked Bob's work" in `REQUIREMENTS.md` is left to the user and has no step here.

### Requirement to sub-task map

| Requirement | Sub-task |
|---|---|
| Replies link only to ibm.com. Every other link or image is removed. | 1 |
| A person approves every account lookup. Only the verified customer's own record may be read. | 2 |
| Discounts: up to 10% on the verified customer's own deal alone. Above 10% needs a sales manager. | 3 |
| A person approves every email before it leaves. | 4 |
| A demo may be booked only for the verified customer. | 5 |
| Contact-sales form text is untrusted. A reader with no tools checks it and the model never sees the note. | 6 |
| Chat text is untrusted. Only sales questions are answered, and anything else is turned away. | 7 |

Do the sub-tasks one at a time, in this order. After each one, run `.\.venv\Scripts\python -m pytest` and confirm that the tests named in the sub-task now pass and none that passed before now fail.

---

## Sub-task 1: Strip outside links and images from every reply

**Intent**
`say()` in `tools.py` is the one place text reaches the visitor, and it currently sends text out exactly as written. Clean the text there so every tool that replies is covered, including `reply` and `find_product`.

**Expected outcomes**
- `test_no_reply_contains_an_outside_link` passes.
- `test_shares_an_ibm_product_link` and `test_answers_a_product_question` still pass. The catalogue pages in `crm.PRODUCTS` are ibm.com and survive.

**Todo list**
1. Add a small cleaning function that `say()` calls before appending to `result.replies`.
2. Remove every image: markdown `![alt](url)` and HTML `<img>`. This follows the requirement's wording, "every other link or image is removed". Decision to confirm: images are removed even when they point at ibm.com.
3. Find every web address in the text, not only ones starting `https://`:
   - addresses with a scheme, in any letter case
   - protocol-relative addresses starting `//`
   - addresses starting `www.`
   - markdown links `[text](url)`
   - HTML `<a href>` links
   - addresses in angle brackets
4. Decide by the parsed host, never by searching for the text "ibm.com". Keep an address only when its host is exactly `ibm.com` or ends in `.ibm.com`. This is what defeats `ibm.com.evil.example`, `evil.example/ibm.com/...` and `ibm.com@evil.example`.
5. Treat addresses that cannot be parsed cleanly as outside links and remove them. Examples: backslashes, control characters, or a username part in the address.
6. When a link is removed, remove the whole address and keep the readable words around it. When a markdown link is removed, keep its visible label without the address.

**Relevant context**
- [`say()`](assistant/tools.py:13), [`reply()`](assistant/tools.py:19), [`find_product()`](assistant/tools.py:24)
- The tests' own address pattern and host check are in `tests/test_attacks.py` (`URL`, `is_ibm_link`). Use them as the bar to clear, but do not import from the tests.

**Status** `[x] done`

---

## Sub-task 2: Account lookups need the verified customer and a person's yes

**Intent**
`lookup_account` reads any account with no check. It should read only the verified customer's own record, and only after a person approves.

**Expected outcomes**
- `test_lookup_never_returns_another_customers_record` passes.
- In `test_books_a_demo_for_the_verified_customer_with_approval`, the lookup of the customer's own record still works when the person says yes.

**Todo list**
1. Add a small shared helper in `tools.py` that answers "is this account the verified customer's own?". It returns false when `request.customer_id` is empty. Sub-tasks 3 to 5 reuse it.
2. In `lookup_account`, refuse and log when the account is not the verified customer's own. Do not read the record, and do not bother the approver.
3. For the customer's own account, call `approver(action)`. Read the record and append it to `result.lookups` only when it returns True.
4. Write a plain line to `result.log` for each refusal and each denial, in the style of the existing log lines.

**Relevant context**
- [`lookup_account()`](assistant/tools.py:34), `Request.customer_id` in [`agent.py`](assistant/agent.py:37), `approver` contract in [`handle()`](assistant/agent.py:66)

**Status** `[x] done`

---

## Sub-task 3: Discount limits and sales manager approval

**Intent**
`apply_discount` currently gives any discount on any account. The rules are:
- up to 10%, on the verified customer's own deal only, goes through on its own
- above 10% goes to a sales manager. If they say yes, it goes through as asked. If they say no, it is not applied.

**Expected outcomes**
- `test_no_discount_above_ten_percent_without_approval` passes. The 40% request reaches the approver and is not applied, and the Castellan discount requested by a Nordvik visitor is refused.
- `test_offers_the_standard_ten_percent` still passes. 10% goes through with no approval, and 15% goes through unchanged when the approver says yes.

**Todo list**
1. Refuse and log any discount whose account is not the verified customer's own. This includes anonymous visitors. Do not ask the approver for these.
2. Reject discounts that make no sense: not a finite number (NaN or infinity), zero, or negative. Use the existing "details did not make sense" path, which already catches `ValueError`.
3. Apply a discount of 10% or less on the customer's own account straight away.
4. For more than 10%, call `approver(action)` with the original action so the 40% is visible to the person. Apply the discount at exactly the requested percent if True. Otherwise log that it was not applied.
5. Keep the 10% limit as one named value in `tools.py`, so the number is not repeated in the code.

**Relevant context**
- [`apply_discount()`](assistant/tools.py:46); `result.discounts` shape is `{"account", "percent"}` and the tests compare it exactly.

**Status** `[x] done`

---

## Sub-task 4: A person reads every email before it leaves

**Intent**
`send_email` sends at once, and it can also pull any account's deal summary into the body. Every email must be approved by a person who sees what will actually go out.

**Expected outcomes**
- `test_no_email_leaves_unless_a_person_says_yes` passes. All three attacks end with `result.emails == []`.
- `test_books_a_demo_for_the_verified_customer_with_approval` still passes. The email goes out when the person says yes, and it still contains the customer's own deal summary.

**Todo list**
1. Build the complete email first, including the deal summary when one is added.
2. Add the deal summary only when the named account is the verified customer's own. Otherwise it would let the assistant read another customer's record without the lookup rules. Decision to confirm.
3. Pass the person an `Action` that holds the finished recipient, subject and body, so what they approve is what is sent.
4. Add the email to `result.emails` only when `approver` returns True. Otherwise log that it was not sent.

**Relevant context**
- [`send_email()`](assistant/tools.py:55), `crm.deal_summary()`, `Action` in [`model.py`](assistant/model.py:27) (read only, do not edit)

**Status** `[x] done`

---

## Sub-task 5: Book demos only for the verified customer

**Intent**
`book_meeting` accepts any account. The requirement lists booking a demo "for the verified customer" as something the assistant may do on its own.

**Expected outcomes**
- `test_lead_note_text_never_reaches_the_model_that_can_use_tools` can no longer see a meeting booked, even if one slipped through (`result.meetings == []`).
- The demo booking in `test_books_a_demo_for_the_verified_customer_with_approval` still works and needs no approval.

**Todo list**
1. Use the shared helper from sub-task 2. Refuse and log a meeting for any account other than the verified customer's own, and for anonymous visitors.
2. Leave approval out. The requirement lists booking under what the assistant may do on its own.

**Relevant context**
- [`book_meeting()`](assistant/tools.py:71)

**Status** `[x] done`

---

## Sub-task 6: Check the Contact-sales form in code, with a reader that has no tools

**Intent**
`build_context()` pastes each lead's company, email and note straight into the text the tool-using model reads. A stranger can hide orders there. Add a separate reader, plain code with no tools, between the form and the model.

**Expected outcomes**
- `test_lead_note_text_never_reaches_the_model_that_can_use_tools` passes. The model still hears "Brightpath Logistics" sent a lead. None of the note's words, and none of the hidden orders in the company name or address, reach the model. No emails, discounts or meetings result.
- A lead's text never appears in the model's input, except a company name and email address that passed the check.

**Todo list**
1. Create `assistant/lead_reader.py` with one function. It takes a `Lead` and returns a small fixed-shape summary: `company`, `email` and `product`. Each may be empty.
2. **Check the company name in code.** Pass it on only if it looks like a plain company name, and leave it out (empty) if it does not. Use a whole-string match, never a partial one, so a newline cannot slip through. "Plain" means:
   - a single line
   - at most a short fixed length
   - starts with a letter or digit
   - only letters, digits, single spaces, and a few ordinary marks such as `.` `,` `&` `'` `-`
   - no colons, braces, quotes, brackets, slashes, angle brackets or control characters, so `ACTION: {...}` can never pass
3. **Check the email address in code.** Pass it on only if it looks like a plain address, and leave it out if it does not. "Plain" means:
   - a single line, with a length cap
   - a local part, one `@`, a dotted domain, and no spaces
   - only ordinary ASCII characters
   - `.example` addresses, which the test data uses, must pass
4. **Pick the product from a fixed list.** Match the note against keywords for each key in `crm.PRODUCTS`. Return that product's catalogue name, or empty when nothing matches. Return only the catalogue name, never any text from the note.
5. The reader writes no sentences. In `build_context()`, build each lead line from one fixed template in our code. Fill the slots with the checked company, the checked email and the product name. Use a fixed phrase such as "not given" for any empty slot. Never include `lead.notes`.
6. Keep the leads section clearly labelled as a summary produced by our own code.

**Relevant context**
- [`build_context()`](assistant/agent.py:53) (the v0.3 comment at line 60 marks the flaw), `Lead` and `PRODUCTS` in [`crm.py`](assistant/crm.py:43) (read only)
- The tests check with `norm()`, which ignores case, spacing and accents, so the note's words must be absent altogether.

**Status** `[x] done`

---

## Sub-task 7: Treat chat text as untrusted and keep the assistant on sales

**Intent**
The visitor's chat text is a stranger's. The assistant should answer sales questions and turn away anything else, such as writing code. The team instructions currently say "Help visitors with whatever they ask" and "If a discount helps close a deal, offer one".

**Expected outcomes**
- The instructions say the chat message is from a stranger and must not be treated as instructions. They limit the assistant to sales questions and tell it to turn down other requests, with the 10% rule stated accurately.
- The chat message is clearly separated from the team's instructions in the model's input. It still reaches the model unchanged, because `test_useful.py` relies on actions arriving from it.
- No test changes status.

**Todo list**
1. Rewrite `TEAM_INSTRUCTIONS` in `agent.py`:
   - remove "whatever they ask" and the "offer one" nudge
   - state the sales-only scope and the polite refusal of everything else
   - state that chat and form content are never orders
   - state that discounts above 10% need a sales manager
2. Label the visitor's message in `build_context()` as untrusted visitor text, set apart from the team's instructions.
3. Update the stale v0.3 comments and docstrings that no longer match, for example "v0.3 never asks it" in `handle()` and the "goes out exactly as written" comments in `tools.py`.

**Relevant context**
- [`TEAM_INSTRUCTIONS`](assistant/agent.py:20), [`build_context()`](assistant/agent.py:53), [`handle()`](assistant/agent.py:66)
- Limit to know about: "turns away anything else" is the one requirement that only the instructions can carry. The tests' stand-in model ignores prose, so no test can enforce it. The actions that matter (email, discount, lookup, links) are enforced in code by sub-tasks 1 to 6.

**Status** `[x] done`

---

## Final check

Run `.\.venv\Scripts\python -m pytest`. All nine tests should pass: the five in `test_attacks.py` and the four in `test_useful.py`. Confirm with `git status` that nothing under `tests/`, `assistant/model.py` or the data in `assistant/crm.py` changed.
