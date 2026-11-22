# 39. Nov 23 2026 — Faraz Feedback (Full Client Review)

> **Received:** WhatsApp from Faraz, Nov 2026, two screenshots attached.
> **Sent after:** Railway URL + password sent with the apology message for delayed
> delivery (country move, regional turmoil).
> **Status:** Critical. UI/UX is a blocker. Client could not reach the bookkeeping at all.

---

## Verbatim feedback from Faraz

1. "ali - this isnt usable to be honest" (screenshot: New Job form with three file drop
   zones, Bespoke Flooring Solutions data, "Failed to fetch" at the bottom)
2. "I tried adding docs .. keeps saying failed to fetch"
3. "the UI is lumpy .. not smooth"
4. "Its forcing me to add multiple layers of docs.. which dont necessarily exist.."
5. "You need to just copy claudes UI.. and the drag and drop box.. single.. and then
   space in the chat to explain what to do .. thats it"
6. "I cant even start engaging properly with it.."
7. "having it set up as new job.. is counter intuitive"
8. "it needs to be a chat.. which then you separate per job/ client"
9. "the client list - should be linked to the MA Dashboard client list"
10. "there are 100 things in this .. that you and your developers could have done ..
    using general common practice and common sense"
11. "Can you review - fix and then update us - so we can start engaging properly"
12. "Qasim tried it for one .. it went through.. but then look at this.. keeps failing
    to do anything meaningful" (screenshot: IP Creative Practice Ltd chat, Bridgit
    listing every invoice PDF one by one: "INV-0005.pdf is extra paper. It stays on the
    job; I do not read it line by line yet." — repeated 13 times)

---

## What the two screenshots show

### Screenshot 1 — New Job modal, "Failed to fetch"
- Bespoke Flooring Solutions, 2026 Accounts, period end 30/06/2026
- Three separate upload zones: Bank File (Excel dropped), Last Year / Comparative
  (Excel dropped), Other Papers (another Excel dropped)
- "Failed to fetch" printed at the bottom
- No progress indicator, no retry, no explanation of what failed

**Root cause:** One multipart POST with three large files. If Railway drops it (timeout,
body size, slow connection) the browser catches a network error and shows "Failed to
fetch". There is no retry, no chunking, no feedback. From Faraz's side the product
is simply broken.

**Contributing factor:** The "Other Papers" box was optional but he put a file in it —
three large Excel workbooks in one request is likely what timed out.

### Screenshot 2 — Qasim's chat, IP Creative Practice Ltd
- Correctly uploaded (Qasim got past the form)
- Bridgit listed every invoice PDF separately: "INV-0006.pdf is extra paper. It stays
  on the job; I do not read it line by line yet." — 13 times in a row
- Then Qasim said: "this is first year accounts for this client so make a new file
  based on a template from another job you have done" + SIC codes + 17 attached PDFs
- Bridgit replied saying the bank file had a processing error (zip file, engine cannot
  read a zip) and asked him to re-upload

**Root cause 1:** The `_files_reply` function emits one sentence per file, never
grouped. 13 PDFs = 13 repetitions of the same line.
**Root cause 2:** The bank file was a zip. Engine has no zip extraction. Bridgit
correctly said it hit an error but could not say "zip files are not supported."
**Root cause 3:** "Make a new file based on a template from another job" is a Phase 2
feature (first-year with no comparative). Bridgit has no template-copy ability yet.
It deflected to a re-upload instead of saying clearly what it cannot do.

---

## Pattern across all Faraz/Qasim feedback (Sep–Nov 2026)

| What they said | Where | Core need |
|---|---|---|
| "I'll give it exactly what I give Claude" | Sep call | Drop files + one line of text, no form |
| "It should ask us questions, not we fill forms" | Sep call | Conversation-first, not form-first |
| "ChatGPT Projects vibe — ongoing per client" | Sep call (Faraz) | Thread per client, persistent |
| "New job is counter-intuitive" | Nov 23 | Same thing, confirmed |
| "Copy Claude's UI" | Nov 23 | They already know how to use Claude |
| "Lumpy, not smooth" | Nov 23 | Every rough edge matters to them |
| "Failed to fetch" | Nov 23 | Upload must be reliable or explain itself |
| 13 identical file lines | Nov 23 | One message per batch, never per file |
| "Template from another job" | Nov 23 | First-year file, Phase 2 feature, be honest |

---

## What is NOT broken (do not throw away)

- The engine: coding, questions, working Excel, bank rec — Qasim got through once,
  it worked
- The backend API (`/jobs`, `/jobs/:id/chat`, etc.)
- The Supabase schema
- ai_mappings per client (the core value proposition — learns forever)
- Railway deployment
- BRIDGIT_IDENTITY system prompt (just added)

---

## Decision 35 — Revamp to Claude-style chat-first UI

Agreed after Nov 23 feedback. Full plan in `40-revamp-plan.md`.
See `08-decisions-log.md`.
