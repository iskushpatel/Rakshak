# Rakshak architecture

## Request path

```mermaid
flowchart LR
  B[Browser] -->|HTTPS| APIGW[API Gateway HTTPS endpoint]
  APIGW --> EB[Elastic Beanstalk: Django + React assets]
  B -->|Cognito sign-in| COG[Cognito User Pool]
  EB -->|verify access JWT| COG
  EB -->|journeys, users, accuracy via IAM auth + TLS| PG[(Private RDS PostgreSQL)]
  EB -->|create bounded schedule| SCH[EventBridge Scheduler]
  SCH --> L[Risk Lambda]
  L -->|RailCore live status, if configured| RAIL[RailCore API]
  EB -->|on-demand high-risk recovery search| L
  L -->|RailCore route search, journeys:read| RAIL
  L --> DDB[(DynamoDB live state and quota counters)]
  EB -->|risk assessment| L
  L --> SNS[SNS notifications]
  F[Family member] -->|unguessable share token, cached read-only snapshot| EB
```

## Responsibilities

- Cognito owns sign-up, email verification, sign-in, and access tokens. Django validates the JWT and scopes every private journey operation to the Cognito `sub`.
- PostgreSQL is the durable source of truth for journeys, events, and accuracy. Private RDS PostgreSQL 18.7 `rakshak-prod-pg` is live. Django connects with RDS IAM database authentication and TLS certificate verification.
- EventBridge Scheduler invokes Lambda every 15 minutes by default, from the first train's scheduled origin departure through the connection train's departure.
- Lambda reads live status from a RailCore key held in Secrets Manager, writes live state to DynamoDB, calculates connection risk, and publishes progressive SNS alerts with a Cognito-subject message attribute. Email subscriptions carry a matching filter policy so one account receives only its own journey alerts.
- For high-risk active journeys, a user can request a later-train search. Django invokes the same Lambda; Lambda uses the shared atomic RailCore request budget and searches the exact transfer-to-destination station route. It filters out the booked second train and only returns scheduled services that depart after the estimated arrival plus transfer buffer. The RailCore key needs `journeys:read` for this optional search.
- The per-account Notifications view stores a default buffer and alert aggressiveness, and supports explicit email opt-in with an SNS confirmation step. Alert thresholds are early (tight risk), balanced (high risk), or critical-only (missed risk). SMS and WhatsApp are not enabled.
- Completed journeys appear in Past journeys with recorded actual outcome and whether an available prediction matched. Cancelled journeys are shown as cancelled without a false prediction result.
- A share token provides public read-only access to a deliberately restricted serialization; it does not expose the owner's email or Cognito subject. Public reads calculate from the latest cached snapshot and never trigger a RailCore request or notification.
- API Gateway provides HTTPS for the current AWS-hosted URL. CloudFront and Route 53 are not required for this deployment.
- Beanstalk app logs stream to CloudWatch with seven-day retention; PostgreSQL logs are KMS-encrypted and retained 30 days. CloudWatch alarms watch the risk Lambda and RDS CPU and publish to a separate operator topic. API Gateway applies a 15 RPS/30 burst throttle.

The diagram describes the current AWS deployment. A RailCore key is in Secrets Manager, but a successful response for an actively running train is still unverified. An email recipient must opt in and confirm from the app before alerts are delivered. The PostgreSQL log group is already associated with the customer's KMS key.

## Reliability and limits

If live train status is missing, stale, or outside the provider request budget, the app reports that source as unavailable and does not substitute simulated delay. The risk score is advisory. Provider coverage, delay reporting, station platform changes, and the approximate platform-change allowance limit confidence.
