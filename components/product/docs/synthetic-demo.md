# Rehearse the synthetic demo on Windows

Use PowerShell in `components\product`. This walkthrough runs entirely on
loopback. Keep **STANDALONE FIXTURE — NOT LIVE** visible. The sample data,
costs, approval records and retest outcomes are scripted.

On a fresh checkout, run `python -m venv .venv` and then
`.\.venv\Scripts\python.exe -m pip install -r requirements-dev.lock`.
Skip installation if that environment is already prepared.

## Window 1 · Start the fixture

Run this privately, before sharing your screen. Keep the temporary operator
token for sign-in and the separate deployer token for the optional final step.

```powershell
$operator = [guid]::NewGuid().ToString('N')
$deployer = [guid]::NewGuid().ToString('N')
$roles = @{}
$roles[$operator] = @{identity_ref='fx-operator'; roles=@('operator','viewer','reviewer')}
$roles[$deployer] = @{identity_ref='fx-ci'; roles=@('deployer')}
$env:KESTREL_FIXTURE_TOKENS = ConvertTo-Json -InputObject $roles -Depth 5 -Compress
$env:KESTREL_FIXTURE_PORT = '18795'
$env:KESTREL_FIXTURE_SCENARIO = 'valid'
$env:KESTREL_FIXTURE_STEP_SECONDS = '0.25'
$env:KESTREL_FIXTURE_RETEST_OUTCOME = 'fixed'
Write-Output "Operator  $operator"
Write-Output "Deployer  $deployer"
.\.venv\Scripts\python.exe -m fixtures.controller.fixture_controller
```

## Window 2 · Start the console

```powershell
$env:KESTREL_MODE = 'standalone'
$env:KESTREL_CONTROLLER_URL = 'http://127.0.0.1:18795'
$env:KESTREL_BIND_HOST = '127.0.0.1'
$env:KESTREL_PORT = '18705'
$env:KESTREL_REVISION = 'local-demo-fixes'
$env:GOOGLE_OAUTH_ENABLED = 'false'
.\.venv\Scripts\python.exe -m server.app
```

## Walkthrough

1. Open the [presentation](http://127.0.0.1:18705/presentation.html) and
   [console](http://127.0.0.1:18705/). The public overview and read-only demo
   are accessible from sign-in. Use the **operator** token for the console.
2. Under **Targets & runs**, keep `lab-1` and `r1`. For this synthetic example,
   acknowledge authorization and choose **Register target metadata**.
   On a repeat visit choose **Use existing target** to copy the target and
   revision without changing the policy, identities or expiry. Genuine changes
   still produce a registration conflict.
3. Select **Start run** and **Open live scan**. For the optional illustrative
   cost display, enter `fixture-model-limits` in **Limits ref** before starting.
   The default `lab-limits` shows zero model calls.
4. In **Warden Safety Center**, wait for `awaiting_approval`, inspect the plan
   and choose **Approve this digest**. The page refreshes automatically.
   A completed example shows four audit records, integrity `valid` and
   completeness `unknown`. The refresh button also reloads both panels.
5. Open **Findings**, filter to **Confirmed** and inspect the synthetic booking
   finding. Show **Knowledge Graph**, return to Warden for the audit, then
   show **Budget & Cost** and **Reports**. Save the JSON and Markdown.
   Verify the selected run ID, `completed` status and `REPORT` stage.

## Optional retest · Window 3

Use this only after the initial report. In a third PowerShell window, enter
the temporary **deployer** token privately when prompted. This advances the
in-memory fixture from `r1` to `r2` once. The operator cannot perform this step.

```powershell
$deployer = Read-Host 'Temporary fixture deployer token'
$event = [guid]::NewGuid().ToString('N')
$headers = @{Authorization="Bearer $deployer"; 'Idempotency-Key'=$event}
$body = @{schema_version='1.0'; request_id=$event; data=@{
    event_id=$event; source='deploy'; target_ref='lab-1'
    previous_revision='r1'; revision='r2'
}} | ConvertTo-Json -Depth 4
Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:18795/v1/events/deploy' -Headers $headers -ContentType 'application/json' -Body $body
```

Return to the original booking finding. Choose **Request retest**, enter
`r2`, submit, and choose **Watch retest run**. When the run finishes, select
**Open retest report**. Both exports identify the original finding, `r1 → r2`,
the scripted outcome and any synthetic evidence references. The original
finding stays at `r1`.

The booking example uses the preset from Window 1. For another rehearsal,
restart the fixture with `still_present` or `inconclusive`. Other example
findings return `inconclusive`. A pending or halted retest reports
`unavailable`. Only an explicit result supports a verdict for the scripted
revision. No deployment or remediation was verified on a real system.

## CLI rehearsal and reset

For a command-line rehearsal at `r1`, use a third window in
`components\product` before the optional deployment. Omit `--reuse-target`
on an empty fixture so the script registers `lab-1`.

```powershell
$env:KESTREL_DEMO_TOKEN = Read-Host 'Temporary fixture operator token'
.\.venv\Scripts\python.exe scripts\demo_flow.py --product http://127.0.0.1:18705 --reuse-target --out-dir .\test-results\demo
```

A successful CLI run exits 0 after validating both exports. Use a fresh
output directory for each rehearsal to avoid confusing old files with
current results. After deploying `r2`, restart the fixture before another
`r1` rehearsal. Stop both servers with Ctrl+C, close the temporary shells
and use a fresh browser session. Run IDs can repeat after a reset.
