# CDK prototype

This CDK stack is an early prototype and is **not** the infrastructure serving the live Rakshak app. The production app currently runs on Elastic Beanstalk behind API Gateway; see [the production runbook](../docs/aws-production-setup.md).

Do not use `npm run deploy` for the production environment. This prototype creates a separate Lambda/API Gateway/CloudFront design and its REST API does not configure Cognito authorization. It has not been verified as a production replacement.

To synthesize this prototype, explicitly set `CDK_DEFAULT_ACCOUNT` and `RAKSHAK_CDK_API_USER_ARN`. Review the template and permissions before deployment. It can create billable AWS resources.

Files under `policies/` are templates containing `${...}` placeholders. Replace them with the correct account/resource values in a private working copy before attaching them. Never commit rendered policies containing account-specific ARNs, credentials, or secret values.
