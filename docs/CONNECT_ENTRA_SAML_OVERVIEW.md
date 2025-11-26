# Amazon Connect ↔ Entra ID SAML Overview

This README explains how the CDK stack wires Microsoft Entra ID (formerly Azure AD) to an Amazon Connect instance using SAML 2.0 federation. It includes high-level flow diagrams plus the moving parts the stack must provision or reference.

## Components

| Layer | Component | Purpose |
| --- | --- | --- |
| Identity | Microsoft Entra enterprise application | Issues SAML assertions after user authentication and conditional access (MFA, CA policies, etc.). |
| AWS Identity | `AWS::IAM::SAMLProvider` + IAM federation role | Validates Entra metadata, backs the SAML trust, and grants `connect:GetFederationToken` to the instance as described in the Amazon Connect admin guide. |
| Contact Center | Amazon Connect instance (`IdentityManagementType = SAML`) | Must be created with SAML 2.0 identity management selected; consumes the SAML assertion and launches the agent experience. |
| Automation | CDK stack + custom resources | Creates the IAM SAML provider/role, updates the Connect instance SSO configuration, and provisions Connect profiles/hierarchy resources referenced by the assertions. |

## Architecture Diagram

```mermaid
graph LR
    subgraph EntraID["Microsoft Entra ID Tenant"]
        U[Agents / Supervisors]
        App[Connect Enterprise App]
    end
    subgraph AWS["AWS Account"]
        Saml[IAM SAML Provider]
        Connect[Amazon Connect Instance]
        Config["CDK Custom Resource&#10;(Connect SAML Config)"]
    end

    U -->|Portal / IdP login| App
    App -->|Signed SAML Response| Saml
    Saml -->|Temporary federation| Connect
    Connect -->|Token/session| U
    Config --> Saml
    Config --> Connect
```

## Authentication Sequence

```mermaid
sequenceDiagram
    participant Agent
    participant EntraID as Entra ID
    participant SAML as IAM SAML Provider
    participant Connect as Amazon Connect
    participant CCP as CCP / Agent Workspace

    Agent->>EntraID: Access Connect enterprise app / portal link
    EntraID-->>Agent: Authenticate + MFA + issue SAML assertion
    EntraID->>SAML: POST SAMLResponse (signed w/ cert)
    SAML->>Connect: Federation with mapped Connect user
    Connect->>CCP: Issue session + routing/security context
    CCP-->>Agent: Load Amazon Connect Contact Control Panel
```

## Detailed Flow

1. **Agent launch**: The agent clicks the Entra enterprise app tile (IdP-initiated) or opens the Connect SAML endpoint (SP-initiated) which redirects to Entra.
2. **Authentication**: Entra enforces conditional access (MFA, device compliance, etc.) and emits the SAML assertion using the enterprise app configuration; usernames must match the Connect `RoleSessionName` requirement for SAML users.
3. **Assertion contents**: Claims include `username`, `email`, `phone_number`, `display_name`, plus optional custom claims that map Entra groups/app roles to Connect security profiles, routing profiles, and hierarchy groups.
4. **IAM federation**: The `AWS::IAM::SAMLProvider` resource—backed by Entra metadata—validates the assertion signature, the IAM role issues `connect:GetFederationToken`, and the session is handed off to Amazon Connect.
5. **Connect session**: Connect matches the `username` to an existing Connect user (provisioned via CDK/automation), applies the referenced routing/security profiles, and launches the CCP.

## CDK Stack Responsibilities

- **Provision IAM SAML provider**: Store the latest Entra metadata XML (entity ID, SSO URL, signing certificate) and expose its ARN to other constructs.
- **Configure Connect SAML**: Use a Lambda-backed custom resource to call `UpdateInstanceAttribute` / `AssociateInstanceStorageConfig` APIs so the Connect instance knows the IdP metadata, ACS URL, and audience URI.
- **Manage Connect resources**: Create the security profiles, routing profiles, and hierarchy groups that SAML claims reference; export their ARNs for attribute mapping.
- **User bootstrap**: Optionally create Connect users (CSV/API) with `IdentityInfo` fields so SAML logins resolve; Connect does not support just-in-time user creation.
- **Rotation hooks**: Re-run the stack (or a dedicated pipeline) when the Entra signing certificate changes so both the IAM SAML provider and Connect SSO attribute metadata stay in sync.

## Operational Notes

- Monitor CloudWatch / CloudTrail for `UpdateInstanceAttribute`, `connect:GetFederationToken`, or SAML auth errors (`AccessDeniedException`, `InvalidRequestException`).
- Store the Entra metadata XML in SSM Parameter Store or Secrets Manager so certificate rotations can occur without code edits, and re-run the stack before the certificate expires.
- Export both the Connect **ACS URL** (use the Region-specific `https://<region>.signin.aws.amazon.com/saml`) and audience from the stack outputs; Entra admins reference these when they configure the enterprise app and relay state.
- Keep pilot users handy for validation; Connect sign-in errors usually indicate mismatched usernames (case-sensitive) or missing security profile mappings.

> Reference: [Configure SAML with IAM for Amazon Connect](https://docs.aws.amazon.com/connect/latest/adminguide/configure-saml.html).


