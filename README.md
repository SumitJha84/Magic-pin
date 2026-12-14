# Vera Merchant Assistant

This project provides a deterministic, context-grounded assistant for the magicpin AI challenge. It includes the required composition module, the canonical JSONL submission, a local HTTP implementation of the five judge endpoints, and multi-turn merchant reply handling.

## Run locally

Requires Python 3.10 or newer; the implementation uses only the standard library.

```powershell
python dataset\generate_dataset.py --seed-dir dataset --out dataset\expanded
python build_submission.py
python smoke_test.py
python app.py
```

The local landing page is at `http://127.0.0.1:8080/`; it shows service status and links to the read-only endpoints. Set `PORT`, `HOST`, `VERA_TEAM_NAME`, `VERA_TEAM_MEMBERS`, and `VERA_CONTACT_EMAIL` as needed. The service serves `/v1/healthz`, `/v1/metadata`, `/v1/context`, `/v1/tick`, and `/v1/reply`. The judge can push updated contexts using increasing versions; a repeated same-version push is an idempotent success, and an older version is rejected with HTTP 409.

## Deploy on Render

The repository includes `render.yaml`, `requirements.txt`, and `.python-version`. Push the project to GitHub, choose **New → Blueprint** in Render, connect the repository, and deploy the `magicpin-vera-api` service detected from `render.yaml`. Render supplies `PORT`; the server binds to `0.0.0.0`. After deployment, check `https://<service-name>.onrender.com/v1/healthz`, then submit `https://<service-name>.onrender.com` as the bot base URL (do not append an endpoint path). Free web services can sleep after 15 idle minutes and take about a minute to wake, so use an always-on plan if the challenge judge needs reliable immediate responses.

`bot.compose(category, merchant, trigger, customer=None)` is usable independently of the HTTP service. `submission.jsonl` is built from the generator's canonical 30 test pairs. Re-run the dataset generator and `build_submission.py` after changing composition rules.

## Approach and tradeoffs

Composition routes by trigger type and uses available source, performance, offer, locality, schedule, and relationship facts. It avoids unsupported discounts and invented citations. Customer outreach requires recorded consent for the applicable reminder or follow-up category and a matching merchant; uncertain consent suppresses the send. The first outbound action includes a WhatsApp template name and parameters. The multi-turn handler detects common auto-replies, honors opt-outs, backs off when appropriate, and moves directly to an approval step after clear intent.

The rules are fast, reproducible, inspectable, and do not require API credentials. They trade flexible language understanding and richer Hindi or regional-language fluency for predictable behavior. Better live context would include current approved appointment inventory, verified offer eligibility, merchant language preference for outbound messages, WhatsApp session/template status, and explicit consent purpose and timestamp per customer.

## Project files

- `bot.py` — deterministic composition function.
- `conversation_handlers.py` — stateful reply policy.
- `app.py` — local HTTP API adapter.
- `dataset/` — supplied seeds and generated expanded challenge dataset.
- `build_submission.py`, `submission.jsonl` — reproducible canonical submission.
- `judge_simulator.py` — supplied optional LLM-based simulator; configure credentials in that file before use.
