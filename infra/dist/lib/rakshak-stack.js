"use strict";
var __createBinding = (this && this.__createBinding) || (Object.create ? (function(o, m, k, k2) {
    if (k2 === undefined) k2 = k;
    var desc = Object.getOwnPropertyDescriptor(m, k);
    if (!desc || ("get" in desc ? !m.__esModule : desc.writable || desc.configurable)) {
      desc = { enumerable: true, get: function() { return m[k]; } };
    }
    Object.defineProperty(o, k2, desc);
}) : (function(o, m, k, k2) {
    if (k2 === undefined) k2 = k;
    o[k2] = m[k];
}));
var __setModuleDefault = (this && this.__setModuleDefault) || (Object.create ? (function(o, v) {
    Object.defineProperty(o, "default", { enumerable: true, value: v });
}) : function(o, v) {
    o["default"] = v;
});
var __importStar = (this && this.__importStar) || (function () {
    var ownKeys = function(o) {
        ownKeys = Object.getOwnPropertyNames || function (o) {
            var ar = [];
            for (var k in o) if (Object.prototype.hasOwnProperty.call(o, k)) ar[ar.length] = k;
            return ar;
        };
        return ownKeys(o);
    };
    return function (mod) {
        if (mod && mod.__esModule) return mod;
        var result = {};
        if (mod != null) for (var k = ownKeys(mod), i = 0; i < k.length; i++) if (k[i] !== "default") __createBinding(result, mod, k[i]);
        __setModuleDefault(result, mod);
        return result;
    };
})();
Object.defineProperty(exports, "__esModule", { value: true });
exports.RakshakStack = void 0;
const cdk = __importStar(require("aws-cdk-lib"));
const dynamodb = __importStar(require("aws-cdk-lib/aws-dynamodb"));
const events = __importStar(require("aws-cdk-lib/aws-events"));
const targets = __importStar(require("aws-cdk-lib/aws-events-targets"));
const lambda = __importStar(require("aws-cdk-lib/aws-lambda"));
const iam = __importStar(require("aws-cdk-lib/aws-iam"));
const sns = __importStar(require("aws-cdk-lib/aws-sns"));
const subscriptions = __importStar(require("aws-cdk-lib/aws-sns-subscriptions"));
const logs = __importStar(require("aws-cdk-lib/aws-logs"));
const path = __importStar(require("path"));
const apigateway = __importStar(require("aws-cdk-lib/aws-apigateway"));
const s3 = __importStar(require("aws-cdk-lib/aws-s3"));
const cloudfront = __importStar(require("aws-cdk-lib/aws-cloudfront"));
const origins = __importStar(require("aws-cdk-lib/aws-cloudfront-origins"));
const s3deploy = __importStar(require("aws-cdk-lib/aws-s3-deployment"));
class RakshakStack extends cdk.Stack {
    constructor(scope, id, props) {
        super(scope, id, props);
        const live = new dynamodb.Table(this, 'JourneyLiveState', {
            partitionKey: { name: 'journey_id', type: dynamodb.AttributeType.STRING },
            sortKey: { name: 'updated_at', type: dynamodb.AttributeType.STRING },
            billingMode: dynamodb.BillingMode.PAY_PER_REQUEST, pointInTimeRecovery: true,
            encryption: dynamodb.TableEncryption.AWS_MANAGED, removalPolicy: cdk.RemovalPolicy.RETAIN,
            timeToLiveAttribute: 'expires_at',
        });
        const alerts = new sns.Topic(this, 'JourneyRiskAlerts', { displayName: 'Rakshak journey risk alerts', enforceSSL: true });
        const email = this.node.tryGetContext('alertEmail');
        if (email)
            alerts.addSubscription(new subscriptions.EmailSubscription(email));
        const worker = new lambda.Function(this, 'RiskEngine', {
            runtime: lambda.Runtime.PYTHON_3_12, handler: 'handler.handler',
            code: lambda.Code.fromAsset(path.join(__dirname, '../../lambda/risk_engine')),
            timeout: cdk.Duration.seconds(30), memorySize: 256,
            logRetention: logs.RetentionDays.ONE_MONTH,
            environment: { LIVE_STATE_TABLE: live.tableName, ALERT_TOPIC_ARN: alerts.topicArn },
        });
        live.grantReadWriteData(worker);
        alerts.grantPublish(worker);
        const apiUser = iam.User.fromUserArn(this, 'RakshakApiUser', props.apiUserArn);
        live.grantReadWriteData(apiUser);
        worker.grantInvoke(apiUser);
        alerts.grantPublish(apiUser);
        apiUser.addToPrincipalPolicy(new iam.PolicyStatement({ actions: ['events:PutEvents'], resources: [`arn:aws:events:${this.region}:${this.account}:event-bus/default`] }));
        const rule = new events.Rule(this, 'JourneyRiskSchedule', { eventPattern: { source: ['rakshak.journey'], detailType: ['RiskAssessmentRequested'] } });
        rule.addTarget(new targets.LambdaFunction(worker, { retryAttempts: 2, maxEventAge: cdk.Duration.hours(1) }));
        const eventsPolicy = new iam.PolicyStatement({ actions: ['scheduler:CreateSchedule', 'scheduler:UpdateSchedule', 'scheduler:DeleteSchedule'], resources: [`arn:aws:scheduler:${this.region}:${this.account}:schedule/default/rakshak-*`] });
        const passRole = new iam.PolicyStatement({ actions: ['iam:PassRole'], resources: [`arn:aws:iam::${this.account}:role/RakshakSchedulerRole`] });
        apiUser.addToPrincipalPolicy(eventsPolicy);
        apiUser.addToPrincipalPolicy(passRole);
        const schedulerRole = new iam.Role(this, 'SchedulerRole', { roleName: 'RakshakSchedulerRole', assumedBy: new iam.ServicePrincipal('scheduler.amazonaws.com') });
        worker.grantInvoke(schedulerRole);
        const journeys = new dynamodb.Table(this, 'Journeys', { partitionKey: { name: 'journey_id', type: dynamodb.AttributeType.STRING }, sortKey: { name: 'updated_at', type: dynamodb.AttributeType.STRING }, billingMode: dynamodb.BillingMode.PAY_PER_REQUEST, pointInTimeRecovery: true, encryption: dynamodb.TableEncryption.AWS_MANAGED, removalPolicy: cdk.RemovalPolicy.RETAIN });
        const api = new lambda.Function(this, 'ProductApi', {
            runtime: lambda.Runtime.PYTHON_3_12, handler: 'api.handler',
            code: lambda.Code.fromAsset(path.join(__dirname, '../../lambda/product_api')),
            timeout: cdk.Duration.seconds(20), memorySize: 256,
            environment: { JOURNEY_TABLE: journeys.tableName, LIVE_STATE_TABLE: live.tableName, RISK_FUNCTION_NAME: worker.functionName, RISK_FUNCTION_ARN: worker.functionArn, ALERT_TOPIC_ARN: alerts.topicArn, SCHEDULER_ROLE_ARN: schedulerRole.roleArn },
        });
        journeys.grantReadWriteData(api);
        live.grantReadWriteData(api);
        worker.grantInvoke(api);
        alerts.grantPublish(api);
        api.addToRolePolicy(new iam.PolicyStatement({ actions: ['scheduler:CreateSchedule', 'scheduler:DeleteSchedule'], resources: [`arn:aws:scheduler:${this.region}:${this.account}:schedule/default/rakshak-*`] }));
        api.addToRolePolicy(new iam.PolicyStatement({ actions: ['iam:PassRole'], resources: [schedulerRole.roleArn], conditions: { StringLike: { 'iam:PassedToService': 'scheduler.amazonaws.com' } } }));
        const rest = new apigateway.LambdaRestApi(this, 'ProductHttpApi', { handler: api, proxy: true, deployOptions: { stageName: 'v1' }, defaultCorsPreflightOptions: { allowOrigins: apigateway.Cors.ALL_ORIGINS, allowMethods: apigateway.Cors.ALL_METHODS, allowHeaders: ['Content-Type', 'Authorization'] } });
        const site = new s3.Bucket(this, 'FrontendBucket', { blockPublicAccess: s3.BlockPublicAccess.BLOCK_ALL, encryption: s3.BucketEncryption.S3_MANAGED, enforceSSL: true, removalPolicy: cdk.RemovalPolicy.RETAIN });
        const distribution = new cloudfront.Distribution(this, 'FrontendDistribution', { defaultRootObject: 'index.html', defaultBehavior: { origin: origins.S3BucketOrigin.withOriginAccessControl(site), viewerProtocolPolicy: cloudfront.ViewerProtocolPolicy.REDIRECT_TO_HTTPS }, errorResponses: [{ httpStatus: 403, responseHttpStatus: 200, responsePagePath: '/index.html', ttl: cdk.Duration.minutes(5) }, { httpStatus: 404, responseHttpStatus: 200, responsePagePath: '/index.html', ttl: cdk.Duration.minutes(5) }] });
        new s3deploy.BucketDeployment(this, 'DeployFrontend', { sources: [s3deploy.Source.asset(path.join(__dirname, '../../frontend/dist'))], destinationBucket: site, distribution, distributionPaths: ['/*'] });
        new cdk.CfnOutput(this, 'JourneyTableName', { value: journeys.tableName });
        new cdk.CfnOutput(this, 'ProductApiUrl', { value: rest.url });
        new cdk.CfnOutput(this, 'FrontendUrl', { value: `https://${distribution.distributionDomainName}` });
        new cdk.CfnOutput(this, 'LiveStateTableName', { value: live.tableName });
        new cdk.CfnOutput(this, 'RiskFunctionName', { value: worker.functionName });
        new cdk.CfnOutput(this, 'RiskFunctionArn', { value: worker.functionArn });
        new cdk.CfnOutput(this, 'AlertTopicArn', { value: alerts.topicArn });
        new cdk.CfnOutput(this, 'EventRuleName', { value: rule.ruleName });
        new cdk.CfnOutput(this, 'ApiUserArn', { value: apiUser.userArn });
        new cdk.CfnOutput(this, 'SchedulerRoleArn', { value: schedulerRole.roleArn });
    }
}
exports.RakshakStack = RakshakStack;
