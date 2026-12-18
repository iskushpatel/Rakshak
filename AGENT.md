# Rakshak project guidance

## Product

Rakshak is a train-connection guardian for travelers in India. A traveler records two scheduled train legs and their transfer station; Rakshak explains the connection window, provides an advisory risk assessment, and can share a read-only status view with family.

Keep the product honest and understandable. Distinguish scheduled facts from live provider data. State when status is missing, stale, pending, or unavailable. Never fabricate train delay, confidence, risk, recommendations, or alternative services. Risk is advisory and platform-change time is approximate.

## Current stack and AWS architecture

- **Web:** React, TypeScript, Vite; the build is served as Django static assets.
- **API:** Django and Django REST Framework on Amazon Elastic Beanstalk.
- **Public entry:** API Gateway HTTPS endpoint.
- **Authentication:** Amazon Cognito; private journey operations are JWT-validated and owner-scoped.
- **Durable data:** Private Amazon RDS PostgreSQL with IAM database authentication and TLS.
- **Monitoring:** EventBridge Scheduler invokes the Python risk Lambda; DynamoDB stores live state and shared request-budget controls.
- **Train data:** RailCore API. Its credential is read server-side from Secrets Manager; never expose it to the browser or source control.
- **Notifications:** SNS email is optional, requires user opt-in and email confirmation, and is filtered to the account. SMS and WhatsApp are disabled.
- **Operations:** CloudWatch logs, alarms, and API Gateway throttling.

For the deployed flow and service responsibilities, use [docs/architecture.md](docs/architecture.md). The deployed HTTPS URL and limitations are in [README.md](README.md).

## Behavior and privacy constraints

- Preserve API payloads, Cognito behavior, owner isolation, share response privacy, and AWS integrations when working on the frontend.
- A family share is read-only, exposes only the restricted share response, and uses cached status. Do not trigger provider calls or notifications from a public share read.
- Keep the actual scheduled transfer gap separate from the traveler's preferred buffer.
- Ask for a transfer station once in the planner; the client maps it to the existing API fields. Do not imply train-number autofill exists.
- High-risk alternate-train search uses RailCore's route endpoint and the shared account request budget. Results are scheduled candidates, not booking or seat-availability promises.
- Email and other notifications must remain opt-in and account-isolated. Do not add paid messaging channels without explicit user direction and required recipient consent.
- For UI-only requests, do not change backend/API behavior. For backend changes, preserve tenant isolation, request limits, freshness checks, and graceful provider-failure handling.

## Development and release

- Backend source is under `backend/`; frontend source is under `frontend/`; Lambda source is under `lambda/risk_engine/`; AWS CDK source is under `infra/`.
- Use the root `.env.example` as the environment-variable reference. Never commit secrets or local environment files.
- Run the Django development server and Vite separately. Local-only permissions and the delay simulator must never be enabled in a public deployment.
- Build the frontend with `npm run build` in `frontend/`, then copy `frontend/dist` to `backend/frontend_dist` before creating a Beanstalk source bundle.
- Preserve the deployed non-frontend source when making a frontend-only release. Check Beanstalk health, public assets, `/api/health/`, and the expected unauthenticated 401 response on private APIs.
- Do not make unrequested AWS resource, IAM, billing, or messaging changes. Do not call RailCore during routine builds or deployments; provider requests count against shared limits.

## Documentation

Update [README.md](README.md) when current release facts, setup, architecture, or known limitations change. Record dated material implementation and AWS decisions in [decision.md](decision.md). Keep [DESIGN.md](DESIGN.md) aligned with the actual interface. Do not store credential values, user data, or account-specific secrets in documentation.
