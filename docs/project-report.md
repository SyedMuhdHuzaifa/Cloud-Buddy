# CloudBuddy

A Next.js and FastAPI prototype for reviewing AWS cost data, estimating emissions, and exploring cost optimization options.

## Local setup

Use Node.js 20.9 or newer and Python 3.10 or newer. In the root, run `npm ci` and `npm run dev`. In a separate terminal, enter `backend`, install with `python -m pip install -r requirements.txt`, then run `python -m uvicorn main:app --host 127.0.0.1 --port 8000`. The backend creates its local SQLite databases on startup.

## Architecture

Open `http://localhost:3000` for the frontend and `http://localhost:8000/docs` for the API. `app/` contains the dashboard, upload, and automation workflows, `lib/api.ts` holds the browser API client, and `backend/` contains the analysis, sync, and automation services. Set `NEXT_PUBLIC_API_URL` if the backend uses a different origin.

## Implementation notes

The upload and sample analysis handlers use FastAPI's worker pool for synchronous analysis so they do not occupy the async event loop. The Python project metadata now includes the dependencies needed by auth and automation.

## Deployable demo

CloudBuddy now stores reports in SQLite, scopes uploaded billing reports to the signed-in owner, and offers a report history page. A Docker Compose stack runs Next.js and FastAPI on a private service network and persists the databases and local encryption key in one volume. The sample analysis can run without AWS credentials.

See the [project README](../README.md) for launch steps.

## Verification checklist

Check `GET /health`, run the sample analysis, then upload a non-sensitive CUR CSV. Compare results across those flows. Reports are stored in SQLite and estimates are illustrative. Verify AWS automation only in an authorized test account.
