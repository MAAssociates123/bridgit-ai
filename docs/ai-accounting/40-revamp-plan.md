# 40. Revamp Plan — Claude-style UI (Nov 23 2026)

> **Trigger:** Faraz feedback in `39-nov23-faraz-feedback.md`.
> **Decision 35:** Chat-first. Claude feel. Bridgit brain behind it.
> **What stays:** Every line of the FastAPI engine, Supabase schema, ai_mappings,
> Railway, BRIDGIT_IDENTITY. Only the front door changes.

---

## The Psychology of This Client

Both Faraz and Qasim are daily Claude users. They already know how to work with an AI:
type a message, drop a file in the same box, let it figure out what to do, answer its
questions. They have a "tidy bank statement" skill saved in Claude. They type one line
("complete the Q ending May 2026 VAT for this client, comparatives attached") and
drop files. That is their entire workflow.

They have never trained an AI tool and they do not intend to. They want to throw the
data at it the way they throw it at Claude and get a working file back.

Faraz also uses ChatGPT Projects for his Airbnb — an ongoing thread per topic, with
memory, where he can drop messages and files and it uses the history. That is exactly
what he described wanting for Bridgit: "a chat which then you separate per job/client."

**The gap was not the engine. The gap was the front door.**

A form with three upload zones, a job type dropdown, and two date pickers does not
feel like Claude. It feels like filing a tax return.

---

## What the new UI looks like

### Landing screen (authenticated)

```
┌─────────────────────────────────────────────────────────┐
│  ⟨M⟩  Bridgit                                  Sign out │
│─────────────────────────────────────────────────────────│
│  CLIENTS               │  Hi Faraz.                     │
│  ─────────────────     │  Drop a bank file or tell me   │
│  Hit Hunters      ●    │  what you're working on.       │
│  Koliqi                │                                │
│  Bespoke Flooring      │  [Bespoke Flooring Solutions ▾]│
│  IP Creative           │                                │
│  + New client          │  ┌───────────────────────────┐ │
│                        │  │  Type or drop files here  │ │
│                        │  │                   ⊕  ➤   │ │
│                        │  └───────────────────────────┘ │
└─────────────────────────────────────────────────────────│
```

- Sidebar: list of clients (each = a Bridgit "project")
- Clicking a client opens that client's thread
- No selected client = neutral home message, composer still works
- One composer: text + file drop, always at the bottom
- No modal. No form. No job type dropdown. No date pickers.

### Client thread

Each client has ONE continuous thread. All jobs for that client appear as labelled
sections within that thread. Bridgit's replies, the working Excel download link,
and the question answers are all in the same scroll.

```
Hit Hunters ─────────────────────────────────────────────
  [Feb 2026 Year-End]
  You uploaded: Countingup CSV, prior year Excel
  Bridgit: I've started coding. 159 of 168 done. 9 questions below.
    Q1 — Amazon £38, 14 Jan. Software or office supplies?
    > Office supplies                        [Answer]
  Bridgit: Got it. I'll use that for Amazon from now on.
  ...
  → Download Working Excel  → Download Chat

[Quarter Ending Aug 2026]                   ← new section same thread
  You: here's the bank CSV, prior attached
  ...
─────────────────────────────────────────────────────────
  ┌───────────────────────────────────────────────────┐
  │  Type here or drop files for Hit Hunters…   ⊕ ➤  │
  └───────────────────────────────────────────────────┘
```

### First message from a new client

User types: "first year accounts for Bespoke Flooring Solutions, SIC codes below" and
drops three files.

Bridgit responds:
> Got it — I can see BankStatement.xlsx (looks like a bank file), Accounts2025.xlsx
> (looks like last year's working file), and QE_MAR_2026.xlsx (I'll store this as
> supporting).
>
> What period are we covering? And is this company accounts or VAT?

User: "year end 30 June 2026, company accounts"

Bridgit processes. No form was ever shown.

---

## Build in four passes

### Pass 1 — Upload that never breaks (1–2 days)

**Problem:** One large multipart POST fails silently with "Failed to fetch."

**Fix:**
- Upload files one by one (sequential fetch calls, not FormData with all files)
- Show progress per file: "Uploading BankStatement.xlsx... done."
- If one upload fails: "BankStatement.xlsx failed to upload — file may be too large
  (max 25MB) or the connection dropped. Try again."
- Never the raw browser "Failed to fetch"
- Zip files: detect at the client side and say "Zip files aren't supported yet.
  Please unzip and re-upload the bank file."

This is one day of work and it unblocks Faraz immediately.

### Pass 2 — Claude-style layout (2–3 days)

Replace the current app shell with:

- **Sidebar:** client list from `GET /jobs/meta/clients` + jobs grouped per client.
  "New client" at the bottom opens nothing — just sets the client name on the composer
  placeholder.
- **Main area:** scrollable message thread for selected client.
- **Composer:** `<textarea>` + file attach button + send. Same `Enter` / `Shift+Enter`
  as today. Files show as chips above the input before sending.
- **Job sections in the thread:** each job in the thread has a thin labelled divider
  showing title + status + download link when ready.
- Remove: New Job modal, Cards/Chat toggle (Chat only), job header fact grid on the
  chat view, three-zone upload form.

The backend does NOT change. `POST /jobs` still creates the job. `POST /jobs/:id/chat`
still handles chat. The UI just wraps them differently.

### Pass 3 — Conversation-first job creation (2 days)

When the user types their first message for a client (or types in the home composer
with no client selected):

1. Front end sends the message + files to `POST /meta/chat` with the client name in
   the body.
2. If files are attached, they go to `POST /jobs/:id/files` after job creation OR
   the first message triggers a job creation flow in the backend.
3. Bridgit's reply asks what it needs (period, job type) in natural language.
4. Second message from user answers that → engine processes.

This means: no form, no dropdowns. Bridgit extracts period/type from the
conversation. If it cannot, it asks one question at a time.

**New backend endpoint:** `POST /clients/:name/chat` — works like `POST /meta/chat`
but is scoped to one client. Creates a job if no active job exists and files are
attached.

### Pass 4 — Reply quality (1 day)

- Fix the N×"I do not read it line by line yet" spam:
  `"Stored 8 supporting documents. I'll code from the bank file."`
- When a zip is uploaded: `"Zip files aren't supported — please unzip and upload the
  bank statement directly."`
- When asked to build from a template (first year, no comparative):
  `"This is a first-year job with no prior file, so I don't have your previous
  coding to work from. I'll ask more questions than usual. You can answer as you go
  and I'll save every answer permanently for this client."`
- Never invent what it can do. Say clearly what it cannot do yet.

---

## What stays exactly as it is

| Component | Status |
|---|---|
| FastAPI engine (resolve, process, bank rec) | Unchanged |
| Supabase schema (ai_jobs, ai_mappings, ai_transactions) | Unchanged |
| `BRIDGIT_IDENTITY` system prompt | Unchanged |
| `/jobs`, `/jobs/:id/chat`, `/jobs/:id/files` endpoints | Unchanged |
| Working Excel generation | Unchanged |
| Bank rec hard gate | Unchanged |
| Railway deploy | Unchanged |
| ai_mappings learning per client | Unchanged |

---

## What is NOT in this pass (be honest with Faraz)

| Feature | When |
|---|---|
| Read invoice PDFs (OCR, match to bank line) | Phase 2 |
| Unzip bank packs | Phase 2 |
| Build first-year file from another job's template | Phase 2 |
| MA Dashboard client list sync | Phase 2 (after chat-first is proven) |
| Letter generation (engagement letters, HMRC letters) | Phase 2 |
| WhatsApp document ingestion | Phase 3 |

---

## Message to Faraz after Pass 1 + 2

> Faraz — reworked it. The form is gone.
>
> It now works like Claude: your clients are on the left, click one, type or drop
> files in the box at the bottom. Bridgit asks what it needs in the chat. No job
> form, no three upload boxes.
>
> The upload failure is also fixed — if a file is too large or the connection drops
> it will tell you exactly which file and why, not just "failed."
>
> Please try it with one real client and tell me what stops you.

---

## Timeline

| Pass | Work | Days |
|---|---|---|
| 1 — Upload reliability | Per-file upload, error messages, zip detection | 1 |
| 2 — Claude layout | Sidebar, thread, composer, remove modal | 2–3 |
| 3 — Convo-first jobs | No form, Bridgit asks in chat | 2 |
| 4 — Reply quality | Grouped file lines, zip message, first-year message | 1 |
| **Total** | | **6–7 days** |
