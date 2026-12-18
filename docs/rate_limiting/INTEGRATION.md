# Rate-limiting integration with current main

Base reviewed: bdf0a44cd70f66d59048d87e71f4111ab6eddc77 (14 December 2026).

This version starts from that GitHub main, not the older evaluated proxy. Only three existing files change: src/config.py (policy options), src/limiter.py (an additional IP admission limiter), and src/prototype.py (admission checks and decision logging). The 157 other tracked main files are unchanged, including session.py, scoring.py, mouse.py, mouse_model.py, mouse_features.py, CAPTCHA/checkout modules, Dockerfile, dependencies, model binaries and detector datasets. Browser JavaScript, mouse injection, forwarding, WebSocket handlers and main() registration are checked against the preservation manifest.

## Policy and retained behaviour

Main's original per-session Limiter.wait()/reset() class is unchanged. Its score-based delays and CAPTCHA-success reset remain. The new AdmissionLimiter/ip_limiter adds a bounded, non-waiting TCP-IP budget before protected API traffic reaches those existing defences. CAPTCHA success resets main's session limiter, not the independent IP safety budget. HTTP 429/Retry-After is an intentional new rate-policy outcome. Rejected requests still go through scoring.on_request(), preserving main's request/RF/telemetry observation hook. Detector session labels are unchanged; an additional rate_limit_key CSV field records the IP budget separately. Arrival timestamps/counters remain.

Default CAPTCHA remains score-triggered as in main; captcha_required responses, browser challenge/retry flow, high-score blocking and checkout guarding are preserved. CAPTCHA_ALWAYS defaults to 0. Only isolated captcha_only/combined evaluation modes set it to 1, explicitly reproducing the earlier unconditional-CAPTCHA experimental condition with SCORING=0. Full mode uses CAPTCHA_ALWAYS=0. Do not confuse isolated ablation results with full live-detector performance.

The Compose override also supplies the existing request RF model directory read-only at /evaluation/bot_detector/models, the path main's scoring.py resolves inside the image. No model/code is changed; the existing image's COPY models handles the mouse model separately.

## Validation

23 tests passed locally on the integrated tree: 12 admission/proxy mechanism checks and 11 preservation/integration checks. These cover score-triggered CAPTCHA, high-risk block precedence, legacy reset with persistent IP budget, separate user labels/shared IP budget, observation of rejected requests, mouse collection after budget exhaustion, browser injection with/without CAPTCHA, existing checkout guarding, model-predictor invocation and original-file/function/script hashes. Local scikit-learn is 1.8.0 while the saved main models declare 1.9.1, so local model invocation emitted compatibility warnings; this is not an accuracy validation. Run the tests in main's unchanged Docker image (scikit-learn 1.9.1) before committing or merging. Real browser/Turnstile/Docker smoke checks remain required. No test suite proves every possible behaviour is unchanged.

## Evidence applicability

Keep the earlier API sweep, purchase comparison and four manual captures in their ORIGINAL project folders. Their original source hashes and raw results remain historical evidence of the version tested. This integration retains main's session delays, default score-triggered CAPTCHA and scoring observations, which differ from the older isolated proxy. Do not relabel old measurements as results from this exact integrated revision. The additional IP admission rule is the same evaluated token-bucket design; the targeted integration tests and browser check establish compatibility, not a repeated end-to-end performance study. Document this distinction in the final report.

## Tests in the matching Docker environment

From this integration worktree:

```powershell
docker compose -f docker-compose.yml -f compose.rate-limit.yml build proxy
$reviewRoot = (Get-Location).Path
docker compose -f docker-compose.yml -f compose.rate-limit.yml run --rm --no-deps --volume "${reviewRoot}:/review:ro" --workdir /review proxy python -m unittest discover -s tests -v
```

Expected: 23 tests and OK. Tests use local test servers and mocked CAPTCHA calls; no real purchases or model-file changes. The read-only mount gives tests the source/model layout and the rest of the unchanged main checkout. The production image's dependency versions are used. Test mounts are not a change to the running application's volumes.

Then start full mode with the added start_proxy.ps1 and perform a real private-browser login, mouse movement and checkout. Check proxy startup confirms request RF load, mouse JSONL receives points, and no startup errors occur. Default full mode may ask for CAPTCHA only when its existing score policy requires it. Do not force the widget to appear by rewriting that policy. A deterministic challenge test is covered by mocked-risk tests and optional isolated CAPTCHA mode.

Do not merge until these local checks pass and any main changes since the pinned base have been reviewed. No automatic commit/push is performed by the installer.

For optional future reproduction with the added PowerShell runners, the old
venv is not copied into this worktree. Pass `-Python "..\COMP3226\.venv-rate-limit\Scripts\python.exe"`
to run_evaluation.ps1/run_checkout_comparison.ps1, or create a suitable new
evaluation environment. This is separate from the matching-version Docker
tests above. No formal study rerun is requested by the installation guide.
