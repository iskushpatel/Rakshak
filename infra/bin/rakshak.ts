#!/usr/bin/env node
import * as cdk from 'aws-cdk-lib';
import { RakshakStack } from '../lib/rakshak-stack';
const app = new cdk.App();
const account = process.env.CDK_DEFAULT_ACCOUNT;
const region = process.env.CDK_DEFAULT_REGION ?? 'ap-south-1';
const apiUserArn = process.env.RAKSHAK_CDK_API_USER_ARN;

if (!account || !apiUserArn) {
  throw new Error('Set CDK_DEFAULT_ACCOUNT and RAKSHAK_CDK_API_USER_ARN before synthesizing this prototype stack.');
}

new RakshakStack(app, 'RakshakMonitoring', {
  env: { account, region },
  apiUserArn,
});
