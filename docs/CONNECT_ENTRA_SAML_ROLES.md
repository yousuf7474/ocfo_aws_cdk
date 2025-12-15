# Entra ID Roles & Groups for Amazon Connect SAML

This README describes the information to collect from the customer, how to model Entra ID groups/app roles, and the step-by-step sequence to hook Microsoft Entra ID SAML into the CDK-managed Amazon Connect instance. Links to the official documentation are included for each phase.

## Inputs to Collect from the Customer

| Input | Why it matters | Owner |
| --- | --- | --- |
| Entra tenant ID & primary domain | Needed for metadata validation and log correlation. | Customer IdP admin |
| Enterprise application (client) ID | Identifies the SAML app that will send assertions. | Customer IdP admin |
| SAML metadata XML + cert expiry | Seeds `AWS::IAM::SAMLProvider`, the IAM federation role trust, and Connect’s SSO config; drives rotation schedule. | Customer IdP admin |
| Claim names for `username`, `email`, `phone_number`, `display_name` | Ensures the CDK custom resource maps the right attributes to Connect users. | Joint |
| Entra groups / app roles → Connect access matrix | Determines which security/routing/hierarchy profiles the stack must create and reference. | Joint |
| Conditional access / MFA requirements | Confirms whether IdP-initiated (required) and optional SP-initiated flows must respect CA policies. | Customer IdP admin |
| User provisioning source & cadence | Guides automation (CSV import, API feed, SCIM) so Connect has matching user objects. | Contact center ops |
| Certificate rotation contacts & lead time | Allows the stack/pipeline to refresh metadata before expiration. | Customer IdP admin |

## Step 1 — Align Connect Constructs (CDK)

1. Define security profiles, routing profiles, and hierarchy groups in the CDK stack (e.g., `Agent`, `Supervisor`, `Admin`, business unit hierarchy).
2. Ensure the Connect instance is created with **SAML 2.0-based identity management**; this choice is immutable per AWS guidance.
2. Export their ARNs or names as stack outputs/SSM parameters so claims can reference them.
3. Decide how `username` will be stored in Connect (UPN, email sans domain, or employee ID) and keep it consistent with the Entra claim; usernames are case-sensitive and must match the `RoleSessionName` in the SAML response.
4. Provision (or reference) an IAM role that trusts the SAML provider and allows `connect:GetFederationToken` for the target instance, per the Amazon Connect configuration doc.

## Step 2 — Model Entra Groups / App Roles

1. In Entra ID, create an enterprise application dedicated to Amazon Connect.
2. Add **app roles** (preferred) or **security groups** that mirror the Connect personas. Example mapping:

| Entra role/group | Intended Connect access | CDK resource to reference |
| --- | --- | --- |
| `connect-agent` | Standard agent CCP only | `SecurityProfile: Agent`, `RoutingProfile: Tier1`, `Hierarchy: ContactCenter/Agents` |
| `connect-supervisor` | Live monitoring + analytics | `SecurityProfile: Supervisor`, `RoutingProfile: Supervisor`, `Hierarchy: ContactCenter/Supervisors` |
| `connect-admin` | Full configuration rights | `SecurityProfile: Admin`, `RoutingProfile: Admin`, `Hierarchy: ContactCenter/Admin` |

3. Decide whether the Entra role will emit a string claim (e.g., `SecurityProfile=Agent`) or a JSON blob. Simple string claims keep the Connect custom resource logic minimal.

Docs: [Define app roles in Entra ID](https://learn.microsoft.com/entra/identity/enterprise-apps/add-app-roles) and [Assign groups to an enterprise app](https://learn.microsoft.com/entra/identity/enterprise-apps/assign-user-or-group-access-portal).

## Step 3 — Attribute & Claim Mapping

| Connect attribute | SAML claim | Example value | Source |
| --- | --- | --- | --- |
| `username` | `http://schemas.xmlsoap.org/ws/2005/05/identity/claims/name` or custom `userPrincipalName` | `agent01@contoso.com` | Entra user `userPrincipalName` |
| `email` | `http://schemas.xmlsoap.org/ws/2005/05/identity/claims/emailaddress` | `agent01@contoso.com` | Entra user `mail` |
| `phone_number` | Custom claim (e.g., `phone_number`) | `+1-202-555-1212` | Entra user `telephoneNumber` |
| `display_name` | `http://schemas.xmlsoap.org/ws/2005/05/identity/claims/displayname` | `Contoso Agent 01` | Entra user `displayName` |
| `SecurityProfileIds` | Custom claim (e.g., `connect_security_profile`) | `Agent` / `Supervisor` | Derived from Entra groups/app roles |
| `RoutingProfileId` | Custom claim (e.g., `connect_routing_profile`) | `Tier1Queue` | Derived from Entra groups/app roles |
| `HierarchyGroupId` | Optional claim `connect_hierarchy` | `US-East/Sales` | Derived from Entra groups/app roles |

Docs: [Amazon Connect SAML attribute requirements](https://docs.aws.amazon.com/connect/latest/adminguide/saml.html#saml-2-0-attributes).

## Step 4 — Configure the Entra Enterprise Application

1. Create/locate the enterprise app and set **Single sign-on** to **SAML**.
2. Upload the **SP metadata** (ACS URL + audience) exported by the CDK stack or Connect console; override the ACS URL to the Region-specific endpoint (for example, `https://us-east-1.signin.aws.amazon.com/saml`) as recommended by AWS.
3. In the **Attributes & Claims** blade, add the mappings from Step 3 (use “Add new claim” for custom attributes).
4. Under **Users and groups**, assign the Entra groups/app roles defined earlier.
5. Configure relay state/destination URLs (for example, CCP) per Amazon Connect requirements.
6. Download the IdP metadata XML; this feeds the CDK stack.

Docs: [Configure SAML-based SSO with Entra ID](https://learn.microsoft.com/azure/active-directory/manage-apps/configure-single-sign-on-saml).  
AWS companion guide: [Enable SAML 2.0 for Amazon Connect](https://docs.aws.amazon.com/connect/latest/adminguide/saml.html).

## Step 5 — Feed the CDK Stack

1. Store the IdP metadata XML in a secure location (S3, SSM SecureString, or Secrets Manager) that the stack can read, and capture the certificate expiry date for rotation alarms.
2. Provide parameters/environment variables for:
   - Entra tenant & application IDs.
   - Claim names used in Step 3.
   - Mapping object that ties Entra roles to Connect profile ARNs (defined in Step 1).
3. The stack should:
   - Create/update `AWS::IAM::SAMLProvider` with the metadata and update the IAM role trust to include any Region-specific `SAML:aud` values.
   - Invoke a custom resource (Lambda) that updates the Connect instance SSO attributes and validates the mapping JSON.
   - Optionally trigger Connect user imports to guarantee `username` parity (Connect lacks just-in-time user creation; add users via CSV/API first).

## Step 6 — Test & Roll Out

1. Ask the customer to supply **pilot accounts** (one per role) already assigned to the enterprise app.
2. Deploy the CDK stack and confirm:
   - IAM SAML provider contains the latest certificate.
   - IAM role can call `connect:GetFederationToken` and connect users exist with the correct routing/security profiles.
3. Validate both **IdP-initiated** (Entra portal tile) and **SP-initiated** (`https://<instance>.awsapps.com/connect/login`) flows.
4. Capture logs:
   - Entra sign-in logs for authentication/MFA success.
   - CloudWatch / CloudTrail for Connect `AccessDeniedException` or attribute mismatches.
5. Document the rotation process (who uploads new metadata, how the stack is re-run) and share the support runbook.

## Useful References

- Amazon Connect SAML federation guide: https://docs.aws.amazon.com/connect/latest/adminguide/saml.html  
- Amazon Connect user attribute mapping: https://docs.aws.amazon.com/connect/latest/adminguide/saml-2-0-attributes.html  
- Microsoft Entra SAML how-to: https://learn.microsoft.com/azure/active-directory/manage-apps/configure-single-sign-on-saml  
- Entra app roles overview: https://learn.microsoft.com/entra/identity/enterprise-apps/add-app-roles  
- Assign groups/roles to enterprise apps: https://learn.microsoft.com/entra/identity/enterprise-apps/assign-user-or-group-access-portal



