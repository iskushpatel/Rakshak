# How Rakshak uses AWS

Rakshak uses AWS for the hosted web/API entry point, sign-in, durable journey records, scheduled monitoring, risk evaluation, live-state storage, notifications, secrets, and operations. RailCore is an external train-data provider; AWS stores its credential securely and calls it from the risk Lambda.

## Deployed request and monitoring paths

```mermaid
flowchart LR
  User[Traveler browser] -->|HTTPS| APIGW[API Gateway]
  APIGW --> EB[Elastic Beanstalk<br/>Django API + React assets]
  User -->|Sign in| Cognito[Amazon Cognito]
  EB -->|Validate JWT| Cognito
  EB -->|IAM DB auth + TLS| RDS[(Private RDS PostgreSQL)]
  EB -->|Create bounded schedule| Scheduler[EventBridge Scheduler]
  EB -->|Immediate risk check or later-train search| Risk[Risk Lambda]
  Scheduler -->|Every 15 minutes during journey window| Risk
  Risk -->|Read provider credential| Secrets[Secrets Manager]
  Risk -->|Live status / route search| RailCore[RailCore API]
  Risk --> Live[(DynamoDB live state + request budget)]
  Risk -->|Owner-scoped message attribute| SNS[Amazon SNS]
  SNS -->|Opt-in + confirmed subscription| Email[Traveler email]
  EB -. logs .-> CW[CloudWatch]
  Risk -. logs + metrics .-> CW
  RDS -. PostgreSQL logs .-> CW
  CW -->|Alarms| OpsSNS[Operations SNS topic]
  Family[Family member] -->|Read-only share token| EB
```

The diagram shows the deployed Beanstalk architecture. The separate `infra/` CDK prototype is not the production stack and has a different API design; see [the prototype note](../infra/README.md).

## AWS services and their jobs

| AWS service | How Rakshak uses it | Data or action |
|---|---|---|
| **API Gateway** | Public HTTPS entry point in front of the app. It forwards requests to Elastic Beanstalk and applies request throttling. | Browser requests to the app and API. |
| **Elastic Beanstalk** | Runs Django and serves the compiled React application. It coordinates authenticated journey operations and invokes AWS services through its instance role. | Journey API requests, static assets, schedule creation, risk requests. |
| **Cognito** | Handles account creation, email verification, sign-in, and access tokens. Django validates the token and uses its subject to scope private journey data to the signed-in account. | User identity and access tokens; journey records remain in PostgreSQL. |
| **RDS PostgreSQL** | Durable relational store for journeys, events, preferences, and recorded outcomes. The database is private; the application connects as the least-privilege app role using short-lived IAM database authentication and TLS verification. | Long-lived application records. |
| **EventBridge Scheduler** | Creates a bounded schedule for an actively monitored connection. The schedule begins at the first train's departure and ends at the onward train's departure; it invokes the risk Lambda on the configured cadence. | Scheduled monitoring events; schedules are removed or stopped when no longer needed. |
| **AWS Lambda** | Runs the Python risk engine. It reads eligible RailCore status, calculates an advisory connection risk, updates live state, and publishes alerts when a configured threshold is reached. The same function handles user-requested later-train searches. | Risk assessments, provider lookups, state updates, and alert messages. |
| **DynamoDB** | Stores current live-status/risk snapshots and atomic application-side request-budget and per-journey cooldown state. This avoids treating old database records as fresh live data and limits duplicate RailCore calls. | Short-lived/high-frequency monitoring state and counters, not the durable journey record. |
| **Secrets Manager** | Holds production secrets, including the Django signing key and RailCore API key. The Beanstalk and Lambda roles receive only the secret access each component needs. | Secret values stay server-side; they are not placed in React or returned by the API. |
| **SNS** | Sends optional journey email alerts after a user opts in and confirms the SNS subscription. A Cognito-subject message attribute and subscription filter keep account alerts isolated. A separate topic receives CloudWatch operator alarms. | Email notifications; SMS and WhatsApp are not configured. |
| **CloudWatch** | Receives application, Lambda, and PostgreSQL logs and exposes operational metrics and alarms. | Troubleshooting and service-health signals. |
| **KMS** | Customer-managed encryption key protects RDS storage and the PostgreSQL CloudWatch log group. | Encryption at rest for those configured AWS resources. |
| **S3** | Stores Elastic Beanstalk application-version bundles used for deployment. | Deployment artifacts; the production website is not hosted from an S3 website bucket. |

## What happens when a traveler creates a journey

1. The browser signs in through Cognito and sends its access token with private API requests.
2. API Gateway forwards the HTTPS request to Django on Elastic Beanstalk. Django validates the token and writes the journey to private RDS PostgreSQL under the account's Cognito subject.
3. Django requests an immediate assessment and creates a bounded EventBridge Scheduler schedule for the journey's monitoring window.
4. The risk Lambda reads the journey inputs. It calls RailCore only when the train run is eligible for a live lookup and the shared request budget/cooldown allows the request.
5. The Lambda calculates an advisory risk, writes the returned status and assessment to DynamoDB, and publishes an SNS message when the account's alert preference requires it.
6. The application presents the latest assessment with its source, freshness, confidence, and next available action. Missing or stale provider data remains labeled as unavailable or stale; it is not replaced by mock data.
7. A public family-share request reads a restricted, cached snapshot. It does not invoke RailCore or send a notification.

## Identity, permissions, and privacy boundaries

- Cognito authenticates the user; it does not store the journey record.
- Django scopes private API queries to the authenticated Cognito subject. The public share endpoint returns a restricted response and does not reveal the owner's email or subject.
- The Beanstalk role accesses RDS through IAM database authentication, reads the Django secret as configured, and invokes only the required monitoring operations.
- The risk Lambda's role reads the RailCore secret and accesses its live-state table and alert topic. Its provider key is never sent to the browser.
- EventBridge Scheduler assumes a dedicated role to invoke the risk Lambda for scheduled checks.
- Journey email is opt-in, requires SNS email confirmation, and is filtered by owner. CloudWatch operator alarms use a separate SNS topic and subscription.


