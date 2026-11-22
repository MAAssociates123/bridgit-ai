# 41. Build Spec — Claude-style UI Revamp

> **Status:** Awaiting green light from Ali.
> **Decision 35** from `39-nov23-faraz-feedback.md`.
> **Plan overview:** `40-revamp-plan.md`.
> **What does NOT change:** FastAPI engine, Supabase schema, ai_mappings, Railway,
> bank rec gate, working Excel generation, BRIDGIT_IDENTITY.
> **Template-from-another-job feature:** parked, not in this spec.

---

## Passes at a glance

| Pass | What | Files touched | Est. |
|------|------|---------------|------|
| 1A | Zip extraction on the backend | `routers/jobs.py`, `job_intake.py` | 0.5 day |
| 1B | Parallel per-file upload + human error messages | `app.html` (JS only) | 0.5 day |
| 2  | Claude-style shell (sidebar clients, thread, composer) | `app.html` (full rewrite) | 2–3 days |
| 3  | Conversation-first job creation | `main.py`, `app.html` | 1–2 days |
| 4  | Reply quality | `routers/jobs.py` (`_files_reply`) | 0.5 day |

Total: **5–6 days.**

---

## Pass 1A — Zip extraction (backend)

### Problem
Qasim uploaded a zip as the bank file. The engine has no zip parser. It fails with a
processing error and Bridgit asks him to re-upload without explaining why.

### Files
- `apps/api/app/routers/jobs.py`
- `apps/api/app/job_intake.py`

### Logic

**New helper in `routers/jobs.py`:**
```python
import zipfile
import io

def _extract_zip(content: bytes) -> list[tuple[str, bytes]]:
    """
    Extract all non-hidden, non-directory entries from a zip.
    Returns list of (filename, content) pairs, skipping:
    - __MACOSX and .DS_Store (macOS artifacts)
    - directories (empty entries)
    - files whose extracted size exceeds MAX_UPLOAD_BYTES each
    """
    result = []
    with zipfile.ZipFile(io.BytesIO(content)) as zf:
        for info in zf.infolist():
            name = info.filename
            if info.is_dir():
                continue
            # skip macOS artifacts
            if "__MACOSX" in name or name.startswith("."):
                continue
            extracted = zf.read(name)
            if len(extracted) > MAX_UPLOAD_BYTES:
                continue  # skip oversized individual files silently
            # use only the basename, not the full path inside zip
            result.append((Path(name).name, extracted))
    return result
```

**Detection point:** inside `_read_upload` or just before `classify_upload` is called.
Both `create_job` and `attach_job_files` call `classify_upload`. Add a pre-step:

```python
def _maybe_unzip(file_name: str, content: bytes) -> list[tuple[str, bytes]]:
    """
    If the file is a zip (by magic bytes PK\\x03\\x04 or .zip extension),
    extract and return all files inside.
    Otherwise return [(file_name, content)] unchanged.
    """
    is_zip = (
        file_name.lower().endswith(".zip")
        or content[:4] == b"PK\x03\x04"
    )
    if not is_zip:
        return [(file_name, content)]
    try:
        files = _extract_zip(content)
    except Exception:
        # Corrupt zip — treat as a single unsupported file
        raise HTTPException(
            status_code=400,
            detail=(
                f"{file_name} is a zip file but could not be opened. "
                "Please unzip it and re-upload the files directly."
            ),
        )
    if not files:
        raise HTTPException(
            status_code=400,
            detail=(
                f"{file_name} is a zip file but contained no readable files. "
                "Please unzip and re-upload."
            ),
        )
    return files
```

**Wire it in `create_job`** — replace the single `bank_file` read with:
```python
if bank_file is not None and bank_file.filename:
    raw = await bank_file.read()
    for fname, content in _maybe_unzip(bank_file.filename, raw):
        content = _read_upload(content, label=fname)
        jobs_store.attach_job_file(job["id"], file_name=fname, content=content,
                                   kind=classify_upload(fname, content))
```

Same pattern for `comparative_file` and each file in `supporting_files`.

**Wire it in `attach_job_files`** (chat paperclip) — same `_maybe_unzip` before
`classify_upload` on each incoming `UploadFile`.

**Result:** Qasim drops a zip with invoices and a bank CSV. The zip is silently
expanded. The bank CSV is classified as `bank` and processed. The invoices become
`supporting`. One reply line: "Stored 13 supporting documents and found 1 bank file
inside the zip. I will code from the bank file."

### No change to: schema, engine, ai_mappings, classify_upload logic.

---

## Pass 1B — Parallel per-file upload + human error messages (frontend)

### Problem
`submitNewJob` does one `fetch("/jobs", { body: fd })` where `fd` is a FormData
with all three files plus metadata. If this request fails (timeout, Railway body
limit, flaky connection) the browser catches a network error and
`String(e.message || e)` becomes `"Failed to fetch"`. There is no way to know which
file caused it or why.

### Design pattern
**Two-step upload over three separate fetches:**

Step 1 — Create the job (metadata only, no files):
```js
// POST /jobs with only title, client_name, job_type, period_start, period_end
// No files. Instant. Returns { id: "..." }
```

Step 2 — Upload each file individually in parallel:
```js
// For each of: bank_file, comparative_file, ...supporting_files
// POST /jobs/:id/files with a FormData containing just that one file
// All three go simultaneously via Promise.allSettled
```

Step 3 — Trigger processing:
```js
// POST /jobs/:id/process (already exists)
```

**Why `Promise.allSettled` not `Promise.all`:**
- `allSettled` does not short-circuit on failure
- If bank.csv succeeds and comparative.xlsx fails, we still upload the bank file
  and start processing; Bridgit asks for the comparative in chat
- Each settled result is inspected and shown as its own status line

### New endpoint needed: `POST /jobs` without files
Current `create_job` already supports optional files (`UploadFile | None = File(None)`).
So `POST /jobs` with just the form fields (no file parts) already works. No backend
change needed for step 1.

**New helper: `POST /jobs/:id/files` for a single file at a time**
This endpoint already exists (`attach_job_files`). The frontend currently uses it
for the chat paperclip. We will also use it for the new-job flow.

### JS design for the new-job form submission

```js
async function submitNewJob(ev) {
  ev.preventDefault();
  const form = ev.target;
  const msg = document.getElementById("new-job-msg");
  msg.textContent = "Creating job…";
  const btn = form.querySelector("button[type=submit]");
  btn.disabled = true;

  // Step 1: create job metadata
  const meta = new FormData();
  meta.append("title", form.title.value);
  meta.append("client_name", form.client_name.value);
  meta.append("job_type", form.job_type.value);
  meta.append("period_start", form.period_start.value);
  meta.append("period_end", form.period_end.value);

  let jobId;
  try {
    const created = await api_form("/jobs", meta);
    jobId = created.id;
  } catch (e) {
    msg.textContent = String(e.message || e);
    btn.disabled = false;
    return;
  }

  // Step 2: upload each file individually in parallel
  const uploads = [];
  const bankFiles = form.bank_file.files;
  const compFiles = form.comparative_file.files;
  const suppFiles = form.supporting_files.files;

  for (const f of [...bankFiles, ...compFiles, ...suppFiles]) {
    if (!f) continue;
    uploads.push({ label: f.name, file: f });
  }

  if (uploads.length) {
    msg.textContent = `Uploading ${uploads.length} file(s)…`;
    const results = await Promise.allSettled(
      uploads.map(({ label, file }) => {
        const fd = new FormData();
        fd.append("files", file);
        return fetch(`/jobs/${jobId}/files`, {
          method: "POST",
          credentials: "same-origin",
          body: fd,
        }).then(async r => {
          const b = await r.json().catch(() => ({}));
          if (!r.ok) throw new Error(typeof b.detail === "string"
            ? b.detail : `${label}: server error`);
          return { label, ok: true };
        });
      })
    );

    // Build a summary of what succeeded and what failed
    const failed = results
      .filter(r => r.status === "rejected")
      .map((r, i) => `${uploads[i]?.label}: ${r.reason?.message || "failed"}`);

    if (failed.length) {
      // Some files failed — report them, still try to process with what landed
      msg.textContent = `Warning: ${failed.join("; ")}. Processing with the rest.`;
      // Small pause so user can read it
      await new Promise(r => setTimeout(r, 1800));
    }
  }

  // Step 3: trigger processing
  msg.textContent = "Processing… this can take a minute.";
  try {
    await api(`/jobs/${jobId}/process`, { method: "POST" });
  } catch (_) {
    // process runs in background — ignore if it fires twice
  }
  closeModal();
  location.hash = "#/job/" + jobId;
  route();
}
```

**Helper `api_form`** — same as `api()` but accepts FormData (no Content-Type override):
```js
async function api_form(path, fd) {
  const res = await fetch(path, {
    method: "POST",
    credentials: "same-origin",
    body: fd,
  });
  if (res.status === 401) {
    setAuthed(false);
    location.hash = "#/login";
    throw new Error("Session expired.");
  }
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    const d = body.detail;
    throw new Error(typeof d === "string" ? d : JSON.stringify(d || res.statusText));
  }
  return body;
}
```

**Result:** Three large Excels upload in parallel. If one fails, Bridgit sees that
file as missing and asks in chat. The user never sees "Failed to fetch"; they see
"BankStatement.xlsx: file too large (max 25MB)" or "Comparative.xlsx: connection
dropped — try again."

---

## Pass 2 — Claude-style shell

### Philosophy
Keep every existing backend route. Only `app.html` changes. The routing model,
CSS tokens, login screen, and sign-out stay as they are. The layout and navigation
are replaced.

### What is removed
- `openNewJobModal` / New Job modal + three-zone form
- `renderEmptyMain` (home screen with home-chat-form)
- `renderJobDetail` as the primary view (it moves to become a panel inside the thread)
- `loadJobDetail` as a full-page load (data still fetched, displayed differently)
- Cards/Chat toggle — Chat only
- `job-slim` bar / `titleBlock` / fact grid as top-of-page chrome

### New layout structure

```
┌──────────────────────────────────────────────────────────┐
│  aside#side  (268px, same as today)                      │
│  ┌──────────────────────────────────────────────────┐    │
│  │  [MA logo]  Bridgit                              │    │
│  │  ─────────────────────────────────────           │    │
│  │  CLIENTS                                         │    │
│  │  [Hit Hunters]          2 open questions  ●      │    │
│  │  [Koliqi & Sons]        needs input        ●     │    │
│  │  [Bespoke Flooring]     ready              ✓     │    │
│  │  [IP Creative]          processing         …     │    │
│  │  ─────────────────────────────────────           │    │
│  │  + New conversation                              │    │
│  │  ─────────────────────────────────────           │    │
│  │  [How it works]  [Light/Dark]  [Sign out]        │    │
│  └──────────────────────────────────────────────────┘    │
│                                                          │
│  main#main  (flex-1)                                     │
│  ┌──────────────────────────────────────────────────┐    │
│  │  [Hit Hunters]                           ·  ···  │    │
│  │                                                  │    │
│  │  ═══════ Feb 2026 Year-End · ready ═══════════   │    │
│  │                                                  │    │
│  │  Bridgit: Coded 159 of 168 lines. 9 open.       │    │
│  │  Bridgit: Q — Amazon £38, 14 Jan. What is it?   │    │
│  │  You: Office supplies                            │    │
│  │  Bridgit: Got it. Saved for this client.        │    │
│  │  [→ Working Excel]  [→ Download chat]            │    │
│  │                                                  │    │
│  │  ═══════ Q1 2026 VAT · processing ════════════   │    │
│  │                                                  │    │
│  │  Bridgit: Processing the bank file now…         │    │
│  │                                                  │    │
│  │                                                  │    │
│  │  ┌────────────────────────────────────────────┐  │    │
│  │  │  Reply or drop files for Hit Hunters…  ⊕ ➤│  │    │
│  │  └────────────────────────────────────────────┘  │    │
│  └──────────────────────────────────────────────────┘    │
└──────────────────────────────────────────────────────────┘
```

### Routing

New hash scheme (keeping backwards compat for old links):

| Hash | Meaning |
|------|---------|
| `#/jobs` | Home — no client selected. Composer shows "Start a conversation…" |
| `#/client/:name` | Client thread for that client |
| `#/job/:id` | (Backwards compat) — resolve the client_name for that job, navigate to `#/client/:name` and scroll to that job section |

`route()` updated to handle `#/client/:name`.

### Sidebar: clients not jobs

`refreshSidebar()` currently groups jobs by client and renders a client label then
job buttons. New version:

- One **client button** per client. Click = `#/client/:name`.
- Under each client: a single status line (the most recent job's status pill + count
  of open questions).
- No job titles in the sidebar — they appear in the thread.
- "+ New conversation" at the bottom: clears selected client, shows prompt in composer.

```js
function renderSidebarItem(clientName, jobs) {
  const latestJob = jobs.sort((a,b) => b.created_at.localeCompare(a.created_at))[0];
  const openQs = jobs.reduce((n, j) =>
    n + ((j.engine?.open_questions_count) || 0), 0);
  const active = currentClient === clientName ? "active" : "";
  return `
    <button type="button" data-client="${esc(clientName)}"
      class="client-row w-full text-left px-3 py-2.5 rounded-lg hover:bg-navy2 ${active}">
      <span class="font-medium text-sm">${esc(clientName)}</span>
      <span class="block text-xs text-muted mt-0.5">
        ${openQs ? `${openQs} open question${openQs>1?"s":""}` : statusPill(latestJob)}
      </span>
    </button>`;
}
```

### Thread: messages + job dividers

`renderClientThread(clientName)`:
1. `GET /jobs` → filter by `client_name === clientName` → sort by `created_at` asc
2. For each job, render a **job section** in the thread
3. At the bottom: persistent composer

**Job section structure (HTML):**
```html
<div class="job-section" data-job-id="...">
  <!-- divider bar -->
  <div class="job-divider">
    <span class="job-divider-title">Feb 2026 Year-End</span>
    <span class="status-pill">ready for review</span>
    <a class="download-link" href="/jobs/.../working-file">Working Excel ↓</a>
  </div>

  <!-- transcript: Bridgit messages + user messages from job.chat -->
  <div class="job-thread-messages">
    <!-- bubble per turn in job.chat -->
  </div>

  <!-- inline questions (if job.status === "needs_input") -->
  <div class="job-questions">
    <!-- same question cards as today, inline in thread -->
  </div>
</div>
```

**Transcript rendering:**
`job.chat` is a JSON array stored in `ai_jobs.chat`. Each entry is `{role, text}`.
Render as Claude-style bubbles:
- `role: "user"` → right-aligned, dark background pill
- `role: "assistant"` → left-aligned, MA logo dot, lighter background

**Composer:**
```html
<div id="composer" class="composer-wrap">
  <!-- file chips appear here when files are attached -->
  <div id="file-chips" class="hidden"></div>
  <div class="composer-row">
    <button id="attach-btn" title="Attach files">⊕</button>
    <input id="file-input" type="file" multiple accept="..." hidden />
    <textarea id="composer-input"
      placeholder="Reply or drop files for Hit Hunters…"
      rows="1"></textarea>
    <button id="send-btn">➤</button>
  </div>
</div>
```

Auto-resize textarea: same logic as today's chat composer (input event, scrollHeight).
Enter sends. Shift+Enter newline.

Dropped files land as chips above the textarea. Each chip has an × to remove.
On Send: upload files first (per-file, as in Pass 1B), then send message.

### CSS additions (tokens stay the same)

```css
.client-row.active { background: var(--bg-2); }

.job-divider {
  display: flex; align-items: center; gap: 10px;
  padding: 8px 0; margin: 24px 0 12px;
  border-top: 1px solid var(--line);
  font-size: 12px; color: var(--muted);
}
.job-divider-title { font-weight: 600; color: var(--ink); font-size: 13px; }

.msg-user {
  align-self: flex-end;
  background: var(--panel); border: 1px solid var(--line);
  border-radius: 18px 18px 4px 18px;
  padding: 10px 14px; max-width: 72%; font-size: 14px;
}
.msg-bridgit {
  align-self: flex-start; display: flex; gap: 10px; align-items: flex-start;
  max-width: 82%;
}
.msg-bridgit-bubble {
  background: transparent; font-size: 14px; line-height: 1.6;
  color: var(--ink);
}
.bridgit-avatar {
  width: 26px; height: 26px; border-radius: 50%; flex-shrink: 0;
  object-fit: cover;
}

.composer-wrap {
  border-top: 1px solid var(--line);
  padding: 12px 16px 16px; background: var(--bg);
}
.composer-row {
  display: flex; align-items: flex-end; gap: 8px;
  border: 1px solid var(--line); border-radius: 14px;
  padding: 8px 12px; background: var(--panel);
}
.composer-row textarea {
  flex: 1; resize: none; background: transparent;
  border: none; outline: none; color: var(--ink);
  font-family: inherit; font-size: 14px; line-height: 1.5;
  max-height: 160px; overflow-y: auto;
}
```

### Scroll behaviour
Thread scrolls to the bottom on:
- Initial load
- Each new message send
- After processing completes (poll updates the thread)

Scroll does NOT jump if the user has scrolled up (check
`el.scrollTop + el.clientHeight < el.scrollHeight - 60` before auto-scrolling).

### Polling
Currently `schedulePoll(id)` polls a job by ID every 2 s. New version polls the
active client's jobs: `pollClientThread(clientName)` calls `GET /jobs` filtered by
client and refreshes the thread diff (append new messages, update job divider status,
add working Excel link when it appears). No full re-render — only new content is
inserted.

---

## Pass 3 — Conversation-first job creation

### Philosophy
The user should never see a form. The first message in a client thread creates the
job if no active job exists.

### New backend endpoint

**`POST /clients/{client_name}/chat`**

```
Body: { message: str, history: list[{role, text}], files: (UploadFile[]) }
```

Logic:
1. Look up jobs for `client_name` (by calling `jobs_store.list_jobs()` filtered).
2. If there is an active job (`status` in `queued|processing|needs_input`) →
   route to `handle_chat(active_job_id, message)`.
3. If there is no active job and files are attached →
   a. Create job with `client_name` and an auto-generated title:
      `f"{client_name} — {datetime.now().strftime('%b %Y')}"`.
   b. Attach files via `_maybe_unzip` → `classify_upload` → `attach_job_file`.
   c. Bridgit's first reply: "I can see [file list]. [Extracted details]. What period
      does this cover, and is this VAT or year-end accounts?" — OR if the period can
      be inferred from the message or file name, skip those questions.
   d. Run `process_job` in background if bank file is present.
4. If no files and no active job → route to `handle_workspace_chat` with the existing
   `portfolio_digest` for this client only.

**Period/job-type extraction from message:**
Call a small helper (no LLM — regex):
```python
import re
_PERIOD_RE = re.compile(
    r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*"
    r"\s*(\d{4})|\b(\d{4})\b", re.I
)
_JOBTYPE_RE = re.compile(
    r"\b(vat|quarterly|quarter|year.?end|annual|company\s+accounts|accounts)\b", re.I
)
def infer_job_type(message: str) -> str | None:
    m = _JOBTYPE_RE.search(message)
    if not m: return None
    t = m.group(1).lower().replace(" ", "_")
    return normalize_job_type(t)
```

If inferred: use it silently.
If not inferred: ask in Bridgit's first reply (one question at a time).

**Add to `main.py`:**
```python
from app.routers.clients import router as clients_router
app.include_router(clients_router)
```

**New file `app/routers/clients.py`** (small):
- Single route `POST /clients/{client_name}/chat`
- Imports `jobs_store`, `handle_chat`, `handle_workspace_chat`
- Returns `{reply: str, job_id: str | None}`

Protected by the existing password middleware (`is_protected_path` already catches
`/jobs/*`; add `/clients` to that list).

### Frontend changes

Composer `sendMessage()` function:

```js
async function sendMessage() {
  const text = composerInput.value.trim();
  const files = pendingFiles; // array of File objects attached as chips
  if (!text && !files.length) return;

  appendUserBubble(text, files.map(f => f.name));
  composerInput.value = "";
  clearFileChips();
  showThinking();

  try {
    if (currentClient) {
      // Upload files first
      let jobId = currentJobId; // most recent active job for this client
      if (files.length) {
        if (!jobId) {
          // Create job first
          const created = await api_form("/jobs", metaFormData(currentClient));
          jobId = created.id;
          currentJobId = jobId;
        }
        await uploadFilesParallel(jobId, files);
      }

      // Send message
      let reply, newJobId;
      if (jobId) {
        // Active job → job chat
        const data = await api(`/jobs/${jobId}/chat`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ message: text }),
        });
        reply = data.reply;
      } else {
        // No job, no files → workspace chat scoped to this client
        const data = await api("/meta/chat", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ message: text, history: chatHistory }),
        });
        reply = data.reply;
      }
      appendBridgitBubble(reply);
      saveChatHistory(text, reply);
    } else {
      // No client selected — global workspace chat
      const data = await api("/meta/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: text, history: chatHistory }),
      });
      appendBridgitBubble(data.reply);
    }
  } catch (e) {
    removeThinking();
    showComposerError(String(e.message || e));
  }
}
```

**"New conversation" sidebar button:**
- Prompts for client name (inline in sidebar, not a modal): a small text input
  that appears below the button, autocompletes from existing clients.
- On enter: `currentClient = name`, `location.hash = "#/client/" + encodeURIComponent(name)`, `renderClientThread(name)`.
- If the client does not exist yet in Supabase, their first job creates them implicitly.

---

## Pass 4 — Reply quality

### Files
- `apps/api/app/routers/jobs.py` — `_files_reply` function

### Current behaviour
One sentence per file, every time, no grouping:
```
"INV-0005.pdf is extra paper. It stays on the job; I do not read it line by line yet."
# × 13
```

### New `_files_reply`

```python
def _files_reply(attached, skipped, *, process_started: bool) -> str:
    lines = []

    # Skipped (duplicates)
    for item in skipped:
        name = item.get("file_name") or "file"
        kind = item.get("kind")
        if kind == "bank":
            lines.append(
                f"{name} is already the bank file on this job - not re-processed."
            )
        else:
            lines.append(f"{name} is already on this job.")

    # Bank + comparative: one line each (clear, specific)
    for item in attached:
        kind = item.get("kind") or "supporting"
        name = item.get("file_name") or "file"
        if kind == "bank":
            lines.append(f"{name} - coding the lines from this now.")
        elif kind == "comparative":
            lines.append(f"{name} - reusing payee codes from this.")

    # Supporting: group all into one line
    supporting = [i for i in attached if (i.get("kind") or "supporting") == "supporting"]
    if len(supporting) == 1:
        lines.append(
            f"Stored {supporting[0].get('file_name','1 document')} as a supporting document."
        )
    elif len(supporting) > 1:
        count = len(supporting)
        # show up to 3 names then "and N more" if many
        names = [i.get("file_name","?") for i in supporting]
        if count <= 3:
            lines.append(f"Stored {count} supporting documents: {', '.join(names)}.")
        else:
            preview = ', '.join(names[:3])
            lines.append(
                f"Stored {count} supporting documents ({preview} and {count-3} more)."
            )

    if process_started:
        lines.append("Processing now - that can take a minute.")

    if not lines:
        return "No files were attached."
    return " ".join(lines)
```

### First-year honest message
In `handle_chat` (chat.py), after `answer_from_job` and before the LLM call,
if `facts["saved_mappings"]` count is 0 AND no comparative is in the uploaded files,
prepend to Bridgit's reply:
```
"This is the first job I have done for [client]. I have no prior coding to draw from,
so I will ask more questions than usual - every answer you give is saved permanently
for this client, so the next job will be much faster."
```
Show this only on the FIRST message of a job (check `len(facts["recent_chat"]) <= 1`).

---

## What is NOT changing

| Item | Why unchanged |
|------|---------------|
| Login screen | Works fine, Faraz has the password |
| `POST /jobs` | Still the job creation endpoint, used by Pass 1B step 1 |
| `POST /jobs/:id/chat` | Main chat route, unchanged |
| `POST /jobs/:id/files` | Reused for per-file upload in Pass 1B |
| `POST /meta/chat` | Home / no-job chat, reused in Pass 3 |
| `POST /jobs/:id/process` | Background processing trigger |
| `/jobs/:id/working-file` | Download link |
| Engine (process_job, resolve, bank_rec) | Untouched |
| Supabase schema | No migrations needed |
| ai_mappings | Core value, untouched |
| BRIDGIT_IDENTITY system prompt | Added last session, stays |
| Railway / Dockerfile | No changes |
| `/board` internal dashboard | Untouched |

---

## File change summary

| File | Change |
|------|--------|
| `apps/api/app/routers/jobs.py` | Add `_extract_zip`, `_maybe_unzip`; wire into `create_job` and `attach_job_files`; rewrite `_files_reply` |
| `apps/api/app/routers/clients.py` | **New file** — `POST /clients/{client_name}/chat` |
| `apps/api/app/main.py` | Include `clients_router`; add `/clients` to `is_protected_path` |
| `apps/api/app/auth.py` | Add `/clients` to `is_protected_path` |
| `apps/api/app/engine/chat.py` | Add first-year prepend logic in `handle_chat` |
| `apps/api/app/static/app.html` | Full shell rewrite (layout, routing, sidebar, thread, composer) |
| `docs/ai-accounting/39-nov23-faraz-feedback.md` | Done |
| `docs/ai-accounting/40-revamp-plan.md` | Done |
| `docs/ai-accounting/41-build-spec-claude-ui.md` | This file |

---

## Acceptance criteria (what "done" means before sending to Faraz)

- [ ] Drop a zip with a bank CSV inside → Bridgit processes the CSV
- [ ] Drop three large files at once → each uploads independently, failure named per file
- [ ] Sidebar shows clients, not jobs
- [ ] Clicking a client opens its thread with all past jobs visible
- [ ] Sending a first message with files creates the job silently (no form)
- [ ] 13 PDFs attached → one line, not 13
- [ ] First job for a new client → Bridgit says it has no prior mappings, one time
- [ ] Download Working Excel link appears inline in the thread when ready
- [ ] `#/job/:id` still works (redirects to `#/client/:name`)
- [ ] Login, sign-out, light/dark theme unchanged
- [ ] `/board` unchanged

---

## Message to Faraz when complete

> Faraz - two things changed.
>
> First: the form is gone. Click your client on the left, type or drop files in the
> box at the bottom, and Bridgit will ask what it needs in the chat. No job types,
> no date pickers, no three upload boxes.
>
> Second: zip files now work. Drop the whole pack and it will find the bank file
> inside.
>
> Try it with one real client and tell me what stops you.
