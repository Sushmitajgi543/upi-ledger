# UPI Ledger

Tracking spend across UPI apps is painful: each app keeps its own history. Upload payment screenshots from any of them and get one deduplicated, categorised ledger. Everything runs locally.

## Architecture

```mermaid
flowchart LR
  UI[Web UI] --> API[FastAPI]
  API -->|image by SHA-256| FS[(Files)]
  API -->|upload + job, one transaction| DB[(SQLite)]
  DB -->|leased claim| W[Worker]
  W --> OCR[OCR] --> P[Parser] --> X[LLM fallback] --> C[Categorise] --> V[Validate + dedup]
  V -->|result + job done, one transaction| DB
  X -.-> O[Ollama]
  C -.-> O
  UI -->|review and correct| API
```

## Run

Python 3.12. [Ollama](https://ollama.com) is optional.

```bash
python -m venv .venv
.venv/Scripts/activate        # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
ollama pull qwen2.5:3b

uvicorn app.api:app           # terminal 1, http://127.0.0.1:8000
python -m app.worker          # terminal 2

pytest
python -m eval.run
```

## Deploy on Render

- Build: `pip install -r requirements.txt && pip uninstall -y opencv-python && pip install opencv-python-headless`
- Start: `bash start.sh`
- Environment: `APP_PASSWORD` (required); `DATA_DIR` set to a persistent disk path to keep data.

## Decisions

| Choice | Why | Alternative | Switch when |
|---|---|---|---|
| SQLite as the queue | One file, atomic with results | Redis, RabbitMQ | Workers span machines |
| Rules first, LLM second | Fast, testable, predictable | LLM extracts everything | Layouts vary too much for rules |
| LLM values must appear in the OCR text | Blocks invented amounts | Trust model output | Never for money |
| Local OCR and model | Receipts stay private | Cloud vision API | Accuracy matters more than privacy |
| Review queue | A wrong number is worse than a delayed one | Accept everything | Measured error rate allows it |

## Failure modes

| Failure | Behaviour |
|---|---|
| Worker crashes mid-job | Lease expires, job is reclaimed, dead after 3 attempts |
| Slow worker finishes late | Lease token mismatch, result discarded |
| Corrupt image | Dead-lettered at once, retry from the UI |
| Ollama down | Rules still work, incomplete receipts go to review |
| Same file uploaded twice | Same hash, no new job |
| Same payment, two screenshots | Unique UTR index marks the second as duplicate |
| Failed or pending payment | Rejected or sent to review, never counted |
| Low OCR confidence, missing field, large amount | Sent to review |

## Evaluation

`python -m eval.run` renders 60 receipts in 3 layouts with random scaling, JPEG noise and dark mode. Seeds 7 and 99 both give 100% on amount, merchant (ignoring spaces), UTR and date, with no wrong auto-accepts.

These receipts are synthetic and the parser was fixed against them, so this is a regression check, not real-world accuracy. The first runs showed fused words and dates, the rupee sign read as another character, and 20 of 60 receipts accepted with the wrong time.

## Limitations

- The OCR model cannot read the rupee sign. If it reads it as a digit, the amount is wrong and may be accepted.
- English receipts only; not yet measured on real app screenshots.
- One shared password (`APP_PASSWORD`) and no user accounts.
- One SQLite writer at a time.
- Without a UTR, duplicates are only flagged.
