# CloudBuddy

A Next.js and FastAPI prototype for reviewing AWS cost data, estimating emissions, and exploring cost optimization options.

## Local setup

Use Node.js 20.9 or newer, Python 3.10 or newer, and a local PostgreSQL database. In the root, run `npm ci` and `npm run dev`. In a separate terminal, enter `backend`, install with `python -m pip install -r requirements.txt`, set `DATABASE_URL` to your PostgreSQL DSN, then run `python -m uvicorn main:app --host 127.0.0.1 --port 8000`.

## Architecture

Open `http://localhost:3000` for the frontend and `http://localhost:8000/docs` for the API. `app/` contains the dashboard, upload, and automation workflows, `lib/api.ts` holds the browser API client, and `backend/` contains the analysis, sync, and automation services. Set `NEXT_PUBLIC_API_URL` if the backend uses a different origin.

## Implementation notes

The upload and sample analysis handlers use FastAPI's worker pool for synchronous analysis so they do not occupy the async event loop. The Python project metadata now includes the dependencies needed by auth and automation.

## Verification checklist

Check `GET /health`, run the sample analysis, then upload a non-sensitive CUR CSV. Compare results across those flows. Report IDs are kept in process memory and estimates are illustrative. Verify AWS automation only in an authorized test account.

## Project report

[Editable report](docs/project-report.md) · [PDF report](docs/project-report.pdf)

See the [documentation index](INDEX.md) for the earlier project notes.
