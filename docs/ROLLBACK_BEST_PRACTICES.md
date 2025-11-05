"""
Best Practices for Rollback in CodePipeline with CDK Stacks

1. CLOUDFORMATION AUTOMATIC ROLLBACK (Default)
   - CloudFormation automatically rolls back failed CREATE/UPDATE operations
   - No additional configuration needed
   - Already enabled by default in CDK stacks

2. CODEPIPELINE STAGE ROLLBACK
   - Enable automatic rollback at the stage level
   - Only works if a previous successful execution exists
   - Configure via pipeline stage settings

3. EVENT-DRIVEN CLEANUP (Current Implementation)
   - EventBridge rule triggers on pipeline failure
   - Lambda function deletes stacks and resources
   - Handles partial deployments

4. BEST PRACTICES SUMMARY:
   ✓ Use CloudFormation's built-in rollback (automatic)
   ✓ Enable CodePipeline stage rollback when possible
   ✓ Implement automated cleanup for partial deployments
   ✓ Monitor deployments with CloudWatch alarms
   ✓ Test rollback procedures regularly
   ✓ Use blue/green deployments for critical services
   ✓ Implement health checks before marking deployment successful
   ✓ Document rollback procedures
   ✓ Set up alerts for failed deployments
   ✓ Use immutable infrastructure patterns

5. RECOMMENDED APPROACH:
   - Layer 1: CloudFormation automatic rollback (default)
   - Layer 2: CodePipeline stage rollback (if available)
   - Layer 3: EventBridge + Lambda cleanup (for partial deployments)
   - Layer 4: CloudWatch alarms + manual rollback procedures
"""

