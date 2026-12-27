# DealPilot

**AI Co-Sell Deal Readiness Assistant** — a Track 2 project for the AWS Partnerships re:Imagined hackathon.

DealPilot helps partner sales teams spot incomplete co-sell opportunities, understand what to fix next, and ask the AWS Partner Central Agent to review a real opportunity. Its local readiness score is explainable and deterministic; the live Partner Central Agent interaction is optional and uses the official MCP server.

## Features

- A working browser dashboard with synthetic opportunities and summary metrics.
- Explainable readiness scoring with field-level evidence and suggested next steps.
- A human review step: the app does not automatically write opportunity data.
- Optional Partner Central Agent chat over MCP using AWS SigV4 credentials.
- AWS and Sandbox catalogs, with Sandbox selected by default.
- No third-party Python packages; the local demo runs on Python 3.10+.

## Run the demo

```bash
python3 server.py
```

Open <http://localhost:8080>. The demo works without AWS credentials and uses synthetic data only.

## Connect to Partner Central

Live mode requires an active Partner Central account, Partner Central Agent MCP access, and AWS credentials authorized for that account. Follow the [AWS MCP setup guide](https://docs.aws.amazon.com/partner-central/latest/developer-guide/mcp-getting-started.html) and configure the AWS CLI with a profile that can sign requests. AWS CLI v2 is recommended.

For example, sign in to the profile you intend to use, then launch DealPilot:

```bash
aws sso login --profile partner
AWS_PROFILE=partner python3 server.py
```

Alternatively, provide `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, and (for temporary credentials) `AWS_SESSION_TOKEN` in the process environment. Never paste credentials into the app, source code, or issue tracker. DealPilot does not persist credentials or live conversation content.

The MCP endpoint is `https://partnercentral-agents-mcp.us-east-1.api.aws/mcp`; requests use SigV4 service `partnercentral-agents-mcp` in `us-east-1`. DealPilot discovers the server's tools at runtime and calls `sendMessage` with your prompt. Use Sandbox for testing. Live requests are sent to AWS, where the Partner Central Agent may ask for confirmation before a write action.

## Readiness score

The local score checks eight visible criteria (required customer context, business need, AWS solution fit, sales stage, close date, next step, AWS engagement, and estimated value). Each criterion contributes its displayed weight to a 100-point score. A failed criterion is shown with a suggested action. The score is a triage aid, not an AWS certification or a prediction of deal success.

## Architecture

```mermaid
flowchart LR
  User[Partner sales user] --> UI[DealPilot browser dashboard]
  UI --> App[Python standard-library web app]
  App --> Score[Explainable readiness scorer]
  Score --> UI
  App --> SigV4[AWS SigV4 MCP client]
  SigV4 --> MCP[Partner Central Agent MCP server]
  MCP --> PC[AWS Partner Central]
  PC --> MCP --> App --> UI
  User -->|reviews and explicitly prompts agent| UI
```

## Agent and business process

```mermaid
flowchart TD
  Start[Select a demo deal or enter an opportunity ID] --> Mode{Choose source}
  Mode -->|Synthetic| Score[Score completeness and deal readiness]
  Mode -->|Partner Central| Ask[Send review-only request to MCP agent]
  Score --> Findings[Show score, gaps, and recommended actions]
  Ask --> Findings
  Findings --> Review[Sales user reviews suggestions]
  Review --> Decision{Ready to proceed?}
  Decision -->|No| Edit[Update deal context or ask a follow-up]
  Edit --> Score
  Decision -->|Yes| Confirm[User explicitly requests any Partner Central change]
  Confirm --> Approval{Partner Central Agent requests approval?}
  Approval -->|Yes| Human[User reviews and responds in the conversation]
  Approval -->|No or read-only| Done[Show result; no automatic write by DealPilot]
  Human --> Done
```

## Measure business impact

The dashboard's demo metrics are derived from synthetic records and are **not** claims about a real team's results. For a hackathon demo, compare the time and missing-field count for a small set of opportunities before and after using DealPilot. Report the sample size and method, and label any synthetic-data results clearly.

## Test

```bash
python3 -m unittest discover -s tests -v
```

## Project layout

- `server.py` — local HTTP server and MCP/SigV4 integration.
- `readiness.py` — deterministic score and synthetic fixtures.
- `static/` — dashboard interface.
- `tests/` — focused unit tests.

## Security and limitations

- Synthetic demo records contain no customer data.
- The local server binds to `127.0.0.1` by default; do not expose it publicly without adding authentication and HTTPS.
- Live MCP requests use the configured AWS identity and are sent to AWS.
- DealPilot calculates the local score but does not directly update Partner Central records. It provides a review conversation with the Partner Central Agent; any write action must be explicitly requested and handled through the Agent's supported approval flow.
- API access, available tools, and write permissions depend on the AWS account and Partner Central configuration.

## License

MIT. See `LICENSE`.
