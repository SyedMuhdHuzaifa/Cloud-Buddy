# CloudBuddy

A Next.js and FastAPI prototype for reviewing AWS cost data, estimating emissions, and exploring cost optimization options.

## Deploy with Docker Compose

```sh
docker compose up --build -d
```

Open http://localhost:3000. Create two demo accounts to try the report history and verify that an upload made by one account is unavailable to the other. You can run the bundled sample analysis without AWS credentials. Uploaded CSVs are limited to 10 MB. The database and local encryption key live together in the `cloudbuddy_data` volume.

The frontend proxies API calls to FastAPI. For a remote installation, put the frontend behind HTTPS, keep FastAPI on the private service network, and back up the data volume. The default Compose port binds to loopback. For separate hosting, set `CLOUDBUDDY_API_INTERNAL` to the API origin at frontend build time. Email and password authentication work out of the box. Configure Google and AWS integrations only for deployments that use them.

## Local setup

Use Node.js 20.9 or newer and Python 3.10 or newer. In the root, run `npm ci` and `npm run dev`. In a separate terminal, enter `backend`, install with `python -m pip install -r requirements.txt`, then run `python -m uvicorn main:app --host 127.0.0.1 --port 8000`. The backend creates its local SQLite databases on startup.

## Architecture

Open `http://localhost:3000` for the frontend and `http://localhost:8000/docs` for the API. `app/` contains the dashboard, upload, and automation workflows, `lib/api.ts` holds the browser API client, and `backend/` contains the analysis, sync, and automation services. To proxy to a different backend in local development, set `CLOUDBUDDY_API_INTERNAL` before starting Next.js.

## Implementation notes

The upload and sample analysis handlers use FastAPI's worker pool for synchronous analysis so they do not occupy the async event loop. The Python project metadata now includes the dependencies needed by auth and automation.

## Verification checklist

Check `GET /health`, run the sample analysis, then upload a non-sensitive CUR CSV. Compare results across those flows. Reports are stored in SQLite and estimates are illustrative. Verify AWS automation only in an authorized test account.

## Project report

[Editable report](docs/project-report.md) · [PDF report](docs/project-report.pdf)

See the [documentation index](INDEX.md) for the earlier project notes.
