# Recording the Delhi bus feed from a Claude Code cloud session

**Repo:** https://github.com/Harshtripathi7355/Delhi-Bus-Reliability (branch `main`)
**Output:** branch [`recordings`](https://github.com/Harshtripathi7355/Delhi-Bus-Reliability/tree/recordings), with one Parquet file per UTC hour, pushed every hour.
**Goal:** 2–3 days of continuous GTFS-RT VehiclePositions, about 115 MB a day.

A cloud session runs `scripts/cloud_record.sh`. The script polls the feed every 15 s and saves each new snapshot. Every 15 minutes it converts finished hours to Parquet and pushes them to the `recordings` branch. It also restarts the recorder if it dies and deletes raw files that are already pushed.

Because data is pushed every hour, a session that dies loses at most about the last hour. Start a new session with the same prompt and recording resumes. Each run writes its own file (`part-<run_id>.parquet`), so a new session never overwrites hours an older one pushed.

---

## Part 1: One-time setup on claude.ai (the person does this)

1. **Connect the repo.** Open claude.ai/code and connect GitHub. Give the Claude GitHub app access to `Harshtripathi7355/Delhi-Bus-Reliability`.
2. **Create a cloud environment** (environment settings in claude.ai/code):
   - **The API key: save it as a network secret, not an environment variable.** In the
     environment's settings, add a network secret for host `dts-backend.transportstack.in`
     with header name `x-api-key` and your key from the Delhi Transport Stack email as the
     value. The agent proxy then injects that header on every request the session makes, in
     every container, so each fresh session is set up with nothing to paste.
     **Never put the key in the repo, in this file, in the prompt, or in an environment
     variable. The repo is public**, and an env var is stored in plain text and shown on the
     session's approval card.
   - **Network access:** saving the secret also allows the host, so there is nothing more to
     do here. If you supply the key some other way instead, the feed host must be reachable:
     choose a custom allowlist and add `dts-backend.transportstack.in`, or choose full access.
     The default "trusted" list does **not** include this host, and the preflight check will
     fail without it.
3. **Start a session** on this repo, branch `main`, in that environment. Paste the prompt from Part 2.

### Why a network secret, and what the proxy does with it

The proxy **replaces** any `x-api-key` the client sends with the saved one; it does not append
a second copy. That distinction matters, because the backend rejects a duplicated `x-api-key`
outright -- sending the *same valid key* twice returns `401` and a 27-byte body, where one copy
returns `200` and a few hundred KB. So a recorder that sends its own header keeps working
unchanged once the secret is saved. This was measured against the live endpoint on 2026-12-18,
both the backend's 401 and the proxy's replace, rather than taken from the documentation.

One consequence for `scripts/cloud_record.sh`: its preflight asserts that `DTS_API_KEY` is
non-empty, so a session relying on the proxy still needs the variable set. Use a placeholder
such as `proxy-injected` in `.env`. The real key never enters the container's filesystem.

## Part 2: Prompt to paste into the cloud session

```
Read docs/CLOUD_RECORDING.md and follow "Part 3: Instructions for the cloud agent" exactly.
Record the Delhi bus feed and push to the `recordings` branch every hour.
Keep this session working (check status every ~30 min) for as long as the session allows.
Do not change any file on main. Never print or commit DTS_API_KEY.
```

---

## Part 3: Instructions for the cloud agent

You are recording raw data for a data-engineering project. The job is long-running and boring on purpose. Your
work is to start it, keep it alive, and report. Do not refactor or "improve" the code during the session.

### Rules
- **Do not modify, commit to, or push `main`.** Push only through the script, which pushes only to the recordings branch.
- **Never print, echo, log or commit `DTS_API_KEY`.** Normally you never hold the real key at
  all: it is saved as a network secret and the proxy injects it, so a placeholder in `.env` is
  enough (Part 1, step 2). If neither the secret nor a key is present, stop and tell the user to
  save the secret in the environment settings. Do not ask them to paste the key to you.
- Do not delete anything on the `recordings` branch, and do not force-push.
- **You may not be the only writer on `recordings`.** The laptop's own hourly compaction task
  pushes there too, so a rejected push is normal rather than a fault. The script handles it:
  `push_retry` rebases onto whatever landed first and tries again, up to four times. Because every
  run writes its own `part-<run_id>.parquet`, two writers never collide on a file. Do not work
  around a rejected push by force-pushing or by resetting the branch.
- Keep the machine light: run one recorder only, and run no other heavy jobs.

### Step 1: Preflight (about 10 s)
```bash
bash scripts/cloud_record.sh preflight
```
It should print three `OK:` lines: feed reachable, git remote reachable, and free disk. If it fails:

| Output | Meaning | What to do |
|---|---|---|
| `FAIL: DTS_API_KEY is not set` | The variable is empty. If the network secret is saved, the real key comes from the proxy and this check just needs *something* set | Put a placeholder in `.env`: `DTS_API_KEY=proxy-injected`. If the preflight then fails with `401`, the secret is not saved -- stop and ask the user to save it. |
| `FAIL: cannot reach the feed host` / timeout / 403 from a proxy | Network allowlist blocks the host | Stop. Ask the user to allow `dts-backend.transportstack.in` (Part 1, step 2). |
| `FAIL: HTTP 401` | The key is wrong or expired | Stop and tell the user. Do not retry in a loop. |
| `FAIL: HTTP 5xx` | The portal is down | Wait 5 min and retry up to 3 times. Then start anyway: the recorder backs off and retries on its own. |
| `FAIL: cannot reach git remote` | GitHub access problem | Stop and tell the user. |

### Step 2: Start recording in the background
```bash
mkdir -p data/logs
nohup bash scripts/cloud_record.sh run > data/logs/cloud_run.out 2>&1 &
echo $! > data/cloud_run.pid
```
- The script installs its own dependencies. It uses `uv` if present, otherwise a venv with pip, which takes about 1 min.
- `DURATION_HOURS` defaults to 72. The script stops on its own after that and pushes the last partial hour.
- If git asks for an identity, set a neutral one for this clone only: `git config user.name "recorder-bot"` and `git config user.email "recorder-bot@users.noreply.github.com"`.

### Step 3: Verify within 2 minutes
```bash
bash scripts/cloud_record.sh status
tail -5 data/logs/recorder.log
```
Healthy looks like this:
- `recorder: alive`
- The heartbeat `status` is `ok`, `errors` is 0 or small, and `written` keeps growing (about 2 per minute).
- The log shows lines like `wrote feed_<ts>.pb.gz entities=3600 bytes=395000`. About 3,000–4,000 entities is normal by day and fewer late at night.

The first push to `recordings` happens 15 min after the start (the branch is created, with a README). The first data file is pushed once the first UTC hour finishes.

### Step 4: Keep the session alive and check about every 30 minutes
In a loop, for as long as the session allows:
1. Wait about 30 min, using any wait mechanism you have.
2. Run `bash scripts/cloud_record.sh status` and `tail -3 data/logs/cloud_record.log`.
3. Report one short line to the user, for example `10:30 UTC: alive, 3,612 buses, 7 hour files pushed, 0 errors`.
4. Act on problems:
   - The `run` process is gone (`kill -0 $(cat data/cloud_run.pid)` fails) → restart Step 2. This is safe: the same run id is reused, so nothing is duplicated.
   - `push failed` appears in `cloud_record.log` more than 3 times in a row → run `cd ../recordings-wt && git status && git log -1` and report to the user. If the git host refuses pushes to `recordings` (for example, the session may only push to certain branch names), restart with `REC_BRANCH=<an allowed branch name> nohup bash scripts/cloud_record.sh run ...` and tell the user which branch holds the data.
   - The heartbeat shows many errors, or `written` has not grown for 10 min → check `tail -20 data/logs/recorder.log`. Feed outages happen, and the recorder backs off and retries by itself. Report the outage, but do not restart in a loop.
   - Disk is below 2 GB free → report it. Already-published raw hours are cleaned automatically, so this should not happen.

### Step 5: Before the session ends (if you can tell it is ending)
```bash
bash scripts/cloud_record.sh publish   # pushes every finished hour now
```
Then tell the user: the last pushed hour, the total files on the branch, and that they should start a new session with the same prompt to continue.

### Report at the end
Give the user the hours recorded (first and last UTC), the number of files pushed, any gaps or outages seen, and the link to the `recordings` branch.

---

## Part 4: Getting the data onto the laptop (the person does this, or local Claude)

```powershell
cd "D:\Harsh Tripathi\Delhi Bus Reliability"
git fetch origin recordings
git worktree add data\recordings recordings      # first time only
git -C data\recordings pull                       # later updates
uv run python -m analytics.profile_rt --glob "data/recordings/date=*/hour=*/*.parquet" --out docs/data_profile_rt.md
```
Each hour can hold several `part-*.parquet` files, one per recorder run. Read them with a glob and dedupe on
`(vehicle_id, vehicle_ts)`.

## Notes
- Times in paths are **UTC** (IST = UTC + 5:30). The date and hour come from the feed header timestamp.
- Cloud mode keeps **Parquet only**; raw `.pb.gz` files are deleted after their hour is pushed, to save space. Parquet keeps every field the feed currently sends (see `ingest/to_parquet.py`). The laptop recorder (`scripts/start_recorder.ps1`) keeps the raw `.pb.gz` files if they are ever needed.
- To test locally (Linux or WSL) without touching GitHub: clone, point `origin` at a local bare repo, then run `DURATION_S=100 PUBLISH_EVERY_S=45 bash scripts/cloud_record.sh run`.
