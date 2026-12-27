# Optimist production baseline — 27 Dec 2026

This is a read-only snapshot for migration planning. No Railway settings, variables, deployments or files were changed.

## Verified production target

- Railway project: `superb-serenity`
- Project ID: `df8e411e-b627-44f4-ba5a-d0683169878b`
- Environment: `production`
- Environment ID: `1d28a49c-3e1e-4d14-bf18-1228e8eb638d`
- Service: `OptimistBot`
- Service ID: `a99d6791-d40c-4fc2-94ea-5582af2de0c8`
- Source repository/branch: `Lixoy1/optimist-bot` / `main`
- Latest deployment: `fe690cf0-9d09-488f-b2a8-f380d0cb5e58`
- Latest deployment status: `SUCCESS`
- Deployment commit: `0032ed967bbf34d4ab6e3d8897e5cb12212303ee`
- Environment health: online, 1 running replica, no recent deployment failures or active Railway health warnings.

A separate Railway project named `Mafia` exists:
- Project ID: `c4b740e5-149f-461d-a5cc-c58cb3881344`
- Its service is `Mafia-Optimisma-bot`, not `OptimistBot`.
- Its latest deployment is FAILED.
- It is not the active Optimist production target.

## Actual deployment configuration

The Railway service dashboard/base config reports:
- Builder: Railpack.
- Dashboard start command: `python optimist_bot_complete_final.py`.
- 0.5 vCPU limit.
- 500,000,000-byte memory limit.
- One replica.
- Sleep application enabled.
- No attached Volume.
- No public domain.
- Region config in the dashboard reports `sfo`.

However, the exact latest deployed commit `0032ed967bbf34d4ab6e3d8897e5cb12212303ee` contains:
- `railway.toml` with `startCommand = "python optimist_entrypoint.py"`.
- `optimist_entrypoint.py` which imports the legacy core and installs the runtime extension modules.

Railway Config-as-Code values override dashboard service settings for that deployment, so the latest deployment is expected to use `optimist_entrypoint.py`, despite the dashboard's base start command showing the legacy file. Deployment-specific effective settings should be confirmed in the deployment details before any future change.

The deployed entrypoint defaults `DATA_DIR` to `/data` and stores `bot_settings_complete_final.json` there. The service has no attached Volume. Therefore this path is ephemeral deployment storage, not a durable migration source. Do not trigger another deployment until the settings file has been exported/backed up through a verified route.

## Variables (names only)

The service currently exposes these variable names:
- `GEMINI_API_KEY`
- `GROQ_API_KEY`
- `HF_TOKEN`
- `OPENROUTER_API_KEY`
- `PIXAZO_API_KEY`
- `TG_TOKEN`

No values were retrieved or included in this report. No Optimist-specific DeepSeek key or dedicated Telegram variable appeared in the service's readable variable-name list.

## Runtime observations, last 24 hours

- Memory measurements were approximately 155–168 MB against a 500 MB configured limit.
- Runtime logs include Telegram `GetUpdates` flood-control responses with retry-after 5 seconds and transient Telegram 502/network errors. This warrants checking for any second polling consumer before cutover; it does not by itself prove a second consumer exists.
- Groq legacy dialogue model `qwen/qwen3.6-27b` returns HTTP 404 model-not-found.
- CBR daily JSON feed returns HTTP 200 with `application/javascript` content type, while the current code expects JSON content type; this produces warnings despite a successful HTTP status.

## GitHub deployment workflow discrepancy

The previous `.github/workflows/railway-deploy.yml` in the default branch targeted project ID `c4b740e5-149f-461d-a5cc-c58cb3881344` (Mafia) while naming service `OptimistBot`. That project contains `Mafia-Optimisma-bot`, not the live Optimist service.

The feature branch now corrects the target to `superb-serenity / OptimistBot`, removes automatic push deployment from this workflow, and requires the literal confirmation `DEPLOY` for manual runs. The default branch remains unchanged until an explicitly reviewed merge.

The Railway service itself is GitHub-connected to `main`. Railway documents that GitHub-connected services autodeploy on commits to the linked branch unless autodeploy is disabled. The connector response does not expose the current autodeploy toggle state. Verify it in the Railway service Settings UI. Consider setting watch paths to Optimist-only files so NOCTURNE/documentation changes cannot accidentally trigger an Optimist rebuild.

## Migration consequences

1. Preserve the active deployment ID and commit for rollback.
2. Before another deployment, export the current `/data/bot_settings_complete_final.json` and verify its SHA-256 and JSON structure.
3. Do not assume Railway ephemeral files will survive a deployment.
4. The Railway service currently has no durable Volume. Adding one is a separate production change and is not required if the final cutover to VPS happens after a verified export.
5. The current bot's production runtime includes the legacy core plus the extension routers installed by `optimist_entrypoint.py`. Regression must cover both layers.
6. Do not change the Telegram token, active polling process, Railway service config, or NOCTURNE while preparing the VPS.

## Actions not performed

- No environment variable values were read.
- No Railway variable, volume, service, region, sleep setting, autodeploy setting or deployment was changed.
- No Railway filesystem was downloaded or modified.
- No VPS SSH connection or command was executed.
- No production process was stopped or restarted.
