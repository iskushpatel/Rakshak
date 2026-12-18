# Rakshak

Rakshak helps travelers in India plan and monitor a connection between two trains. It keeps both train legs and the transfer window together, explains the available risk assessment and live-data freshness, and offers a read-only status page for family.

## Live application

- **App (HTTPS):** [Rakshak](https://lf5giggohl.execute-api.ap-south-1.amazonaws.com)
- **AWS region:** `ap-south-1`
- **Current release:** Elastic Beanstalk `v35-mobile-width`
- **Health check:** [`/api/health/`](https://lf5giggohl.execute-api.ap-south-1.amazonaws.com/api/health/)

Sign in or create an account with Cognito. Journey records and management APIs require authentication and are scoped to the signed-in account. The public health endpoint does not expose journey data.

## Features

- Guided two-train planning with the transfer station entered once and times labeled in Indian Standard Time.
- Separate display of the scheduled transfer window and the traveler's preferred minimum buffer.
- Journey monitoring, risk explanation, freshness and confidence indicators, and retry/recovery actions when supported by available data.
- Alternate scheduled-train search for high-risk journeys through RailCore; results are candidates, not ticket or seat guarantees.
- Finish, cancel, and restart flows, plus a Past journeys view and prediction-outcome reporting.
- Account preferences for default buffer and alert timing.
- Optional email alerts. The account owner opts in and confirms the Amazon SNS subscription; messages are filtered to that account.
- Read-only family sharing using a restricted, unguessable-token response. Public reads use cached status and do not request new provider data.
- Responsive timetable-inspired interface with explicit loading, empty, error, stale, pending, and unavailable states.

## AWS architecture

```mermaid
flowchart LR
  Browser -->|HTTPS| APIGW[API Gateway]
  APIGW --> EB[Elastic Beanstalk: Django and React assets]
  Browser -->|Sign-in| Cognito[Amazon Cognito]
  EB -->|JWT validation| Cognito
  EB -->|IAM DB auth + TLS| RDS[(Private PostgreSQL)]
  EB --> Scheduler[EventBridge Scheduler]
  Scheduler --> Lambda[Risk Lambda]
  EB -->|Risk check / later-train search| Lambda
  Lambda -->|Read secret and provider calls| Secrets[Secrets Manager] --> RailCore[RailCore API]
  Lambda --> DynamoDB[(DynamoDB live state and request budget)]
  Lambda --> SNS[Amazon SNS email alerts]
  Family[Family member] -->|Read-only cached share| EB
```

Elastic Beanstalk serves the Django API and compiled React assets. API Gateway provides the public HTTPS endpoint. Cognito authenticates users; private RDS PostgreSQL stores durable journey data. EventBridge Scheduler invokes the risk Lambda, which uses DynamoDB for live state and quota controls. RailCore credentials are held in Secrets Manager and are used only server-side. SNS email alerts require explicit opt-in and confirmation.

The `infra/` CDK project is an early, separate prototype and is not the live production stack. It creates a different API design and does not configure Cognito authorization; read [infra/README.md](infra/README.md) before using it. Production release guidance is in [the AWS runbook](docs/aws-production-setup.md).

## Run locally

Use Python 3.12 and Node.js. The Django development server uses local SQLite when no database URL is configured. Keep the frontend and backend in separate terminals.

### Backend

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
$env:DJANGO_DEBUG='true'
python manage.py migrate
python manage.py runserver
```

### Frontend

```powershell
cd frontend
npm install
npm run dev
```

For a production frontend build, configure the public Cognito User Pool and app-client identifiers as `VITE_COGNITO_USER_POOL_ID` and `VITE_COGNITO_APP_CLIENT_ID`, then run `npm run build`. Copy the build output into `backend/frontend_dist` before packaging the Beanstalk application. The identifiers are public client configuration; never put credentials, API keys, or secrets in Vite variables.

Local permissions and the delay simulator are for development only. They must not be enabled on a public deployment. See [`.env.example`](.env.example) for configuration names and safe placeholders.

## Data and safety notes

- RailCore live status can be stale, unavailable, rate-limited, or unsupported for a particular train run. A configured key has `live:read` and `journeys:read`; a recent successful response for an actively running train still needs confirmation.
- Risk is advisory, not a guarantee. Platform-change time is approximate. Verify train status with the railway before acting on an estimate.
- Alternate-train search returns scheduled candidates; it does not confirm a train is running or that seats are available.
- Train-number-only schedule autofill is not part of the current API. Enter and verify station names, train numbers, and times from a reliable timetable or ticket.
- SMS and WhatsApp are disabled. Email alerts are optional and may incur charges if applicable SNS allowances are exceeded.
- The current RDS deployment is Single-AZ with one-day automated backups under the AWS account's plan limits. Review the recovery notes in the AWS runbook.
- The operator CloudWatch alarm topic has no confirmed email subscriber; alarm state remains available in CloudWatch.

## Documentation

- [Architecture](docs/architecture.md)
- [AWS production and recovery runbook](docs/aws-production-setup.md)
- [Live train provider and request limits](docs/live-train-provider.md)
- [Risk-engine behavior](docs/risk-engine.md)
- [UI and train data entry](docs/ui-and-data-entry.md)
- [Demo walkthrough](docs/demo-script.md)
- [Design system](DESIGN.md)
- [Product brief](PRODUCT.md)
- [Decision log](decision.md)

## Security

Do not commit `.env` files, AWS credentials, RailCore keys, database passwords, private keys, Cognito tokens, or customer data. Store production secrets in AWS Secrets Manager or the approved secure service configuration. Public journey links are read-only but should still be shared only with intended recipients.
