# Troubleshooting: BucketDeployment Custom Resource Deletion Failures

## Problem

When deleting CloudFormation stacks that contain `BucketDeployment` resources, you may encounter this error:

```
CloudFormation did not receive a response from your Custom Resource. Please check your logs for requestId [xxx]. 
If you are using the Python cfn-response module, you may need to update your Lambda function code so that 
CloudFormation can attach the updated version.
```

## Root Causes

The `BucketDeployment` construct creates a custom resource Lambda function that:
1. Uploads files to S3 during stack creation/update
2. Deletes files from S3 during stack deletion

Common causes of deletion failures:

1. **Missing S3 Delete Permissions**: The Lambda doesn't have permission to delete the S3 objects it created
2. **Lambda Timeout**: The Lambda times out while trying to delete objects
3. **Log Group Deletion Race Condition**: The Lambda's CloudWatch Log Group is deleted before the Lambda completes, preventing error logging
4. **KMS Key Deletion**: The KMS key used for encryption is deleted before the Lambda can decrypt/delete objects
5. **Bucket Deletion**: The S3 bucket is deleted before the Lambda can clean up objects

## Solution Applied

The following fixes have been implemented in `external_refs_stack.py`:

### 1. Added S3 Delete Permissions
```python
# Grant the deployment Lambda permission to delete objects during stack deletion
artifacts_bucket.grant_delete(prompt_deployment.handler_role, "prompts/*")
artifacts_bucket.grant_read(prompt_deployment.handler_role, "prompts/*")
```

### 2. Increased Memory Limit
```python
memory_limit=512,  # Increased from 256 to help prevent timeouts during deletion
```

## Manual Resolution Steps

If you encounter this error, follow these steps:

### Step 1: Check Lambda Logs

Find the custom resource Lambda function:
- Look for a function named like `CustomCDKBucketDeployment...` or `DeployPromptCustomResource...`
- Check CloudWatch Logs for the function
- Look for the requestId mentioned in the error message

```powershell
# Find the Lambda function
aws lambda list-functions --query "Functions[?contains(FunctionName, 'BucketDeployment') || contains(FunctionName, 'DeployPrompt')].FunctionName"

# Check logs (replace FUNCTION_NAME with actual function name)
aws logs tail /aws/lambda/FUNCTION_NAME --follow
```

### Step 2: Manually Delete S3 Objects (If Needed)

If the Lambda cannot delete the objects, manually delete them:

```powershell
# List objects in the prompts prefix
aws s3 ls s3://YOUR_BUCKET_NAME/prompts/ --recursive

# Delete the objects
aws s3 rm s3://YOUR_BUCKET_NAME/prompts/ --recursive
```

### Step 3: Retry Stack Deletion

After manually cleaning up S3 objects, retry the stack deletion:

```powershell
# Delete the stack again
aws cloudformation delete-stack --stack-name YOUR_STACK_NAME
```

### Step 4: Force Delete Failed Resources (Last Resort)

If the stack is stuck in `DELETE_FAILED` state:

```powershell
# 1. Delete the failed custom resource from the stack template
#    (This requires modifying the stack template - use with caution)

# 2. Or, manually delete the Lambda function and retry
aws lambda delete-function --function-name FUNCTION_NAME

# 3. Then retry stack deletion
aws cloudformation delete-stack --stack-name YOUR_STACK_NAME
```

## Prevention

To prevent this issue in future deployments:

1. **Ensure Proper Permissions**: Always grant delete permissions to `BucketDeployment` handler roles
2. **Monitor Deletions**: Watch CloudWatch Logs during stack deletion
3. **Clean Up Manually First**: If you know a stack will be deleted, manually empty the S3 bucket first
4. **Use Removal Policies**: Consider using `RemovalPolicy.RETAIN` for critical resources if deletion failures are acceptable

## Related Resources

- [AWS CDK BucketDeployment Documentation](https://docs.aws.amazon.com/cdk/api/v2/docs/aws-cdk-lib.aws_s3_deployment.BucketDeployment.html)
- [CloudFormation Custom Resources](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/template-custom-resources.html)
- [Troubleshooting CloudFormation Stack Deletions](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/troubleshooting.html#troubleshooting-errors)

