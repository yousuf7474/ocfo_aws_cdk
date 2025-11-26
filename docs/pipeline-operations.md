# Pipeline Operations Guide

This repository now relies solely on native CloudFormation rollbacks. When a
CodePipeline execution fails:

1. Open the CloudFormation console, pick the failed stack, and read the Events
   tab to identify the first resource in `FAILED` or `ROLLBACK_IN_PROGRESS`.
2. Fix the template or deploy code that caused the failure and push the change;
   CodePipeline will start a fresh execution automatically.
3. If CloudFormation reports that the resource already exists (Connect instance,
   Lex bot, log group, etc.), delete **only that specific resource** via the AWS
   Console/CLI and hit **Retry** on the CloudFormation stack. Do not run
   `cdk destroy` unless you intend to wipe the entire environment.
4. Avoid tearing down shared infrastructure between retries. The pipeline now
   reuses service-linked roles (SLRs), Amazon Connect instances, log groups, and
   artifacts buckets across deployments.

## When stack deletion stalls

- SLRs are retained by default. CloudFormation will leave them in place, so IAM
  propagation delays no longer block retrying a deployment.
- If you *must* delete an SLR (for a full teardown), first remove every
  dependent resource (Connect queues, routing profiles, Lex bots, Wisdom
  assistants, etc.), then delete the SLR and re-run the stack delete.
- The destruction script (`scripts/destroy.ps1`) skips SLR removal unless you
  explicitly pass `-RemoveServiceLinkedRoles`.

### Service-linked role cleanup checklist

1. **Confirm the blocker:** open the CloudFormation stack’s Events tab and read
   the latest `DELETE_FAILED` message (e.g., “Role cannot be deleted because…”)
   to identify the exact SLR/resource.
2. **Clear Connect resources:** run the relevant `aws connect delete-*`
   commands until both `aws connect list-queues --instance-id …` and
   `aws connect list-routing-profiles --instance-id …` return zero items. Make
   sure prompts, quick connects, hours of operation, and Wisdom assistants are
   gone as well.
3. **Clear Lex resources:** run `aws lex-models-v2 list-bots`, `list-exports`,
   and `list-imports`. Delete anything still in `Processing` or `Available`.
4. **Wait for IAM propagation:** after detaching the last dependency, wait
   5–10 minutes before retrying `aws cloudformation delete-stack` or enabling
   `-RemoveServiceLinkedRoles` in `scripts/destroy.ps1`.
5. **Manual fallback:** if deletion is still stuck, cancel the rollback,
   delete the SLR manually with
   `aws iam delete-service-linked-role --role-name <name>`, and retry the stack
   delete. Only do this after steps 2–4 succeed.

## Pre-deployment checklist

- Run `cdk diff` / `cdk deploy` in a dev account before merging.
- Ensure templates import or reference existing shared resources instead of
  recreating them (SSM parameters, Connect instance IDs, etc.).
- Keep the Amazon Connect instance alias stable; stacks now retain the instance
  and its service-linked role, so subsequent deploys reuse them automatically.
- CloudWatch log groups and Lambda log groups use `RemovalPolicy.RETAIN`, so
  diagnostics remain available across pipeline runs.

