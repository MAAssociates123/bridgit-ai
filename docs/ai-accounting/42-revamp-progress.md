# 42. Revamp progress — 23 Nov 2026

> Spec: [41-build-spec-claude-ui.md](./41-build-spec-claude-ui.md)
> Feedback: [39-nov23-faraz-feedback.md](./39-nov23-faraz-feedback.md)
> Decision 35 in [08-decisions-log.md](./08-decisions-log.md)

## Done this session

| Pass | What landed |
|---|---|
| 1A | Zip packs unpack in `create_job`, chat attach, and `POST /clients/{name}/chat`. Excel files stay intact (they are zip containers). macOS junk is skipped. |
| 1B | The composer uploads each file on its own request, in parallel. A dead connection names the file instead of "Failed to fetch". |
| 2 | `/app` is a client sidebar and one thread. Jobs are sections inside that thread. Questions, Working Excel, and chat sit there. `#/job/:id` opens that client's thread. |
| 3 | New conversation asks only for a client name. The first files create the job. A message with no job yet uses `POST /clients/{name}/chat`. |
| 4 | Supporting files are one sentence. The first reply with no saved coding and no comparative says this is the first job for that client. |

## Left parked

- Building a first-year file by copying another job's template
- Reading invoice PDFs line by line
- MA dashboard client list
- Deleting older docs

## Before Faraz sees it

Deploy this build to Railway, then send the existing `/app` link. The password is unchanged.
