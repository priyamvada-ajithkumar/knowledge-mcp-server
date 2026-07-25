# IT Security Policy (v3.2)

## Access Management
All access to company systems follows the least-privilege principle. Role-based
access control (RBAC) groups are reviewed quarterly by department leads. Access
requests must be submitted through the IT service desk with manager approval.
Multi-factor authentication (MFA) is mandatory for all cloud services, VPN
connections, and administrative accounts.

## Password Requirements
Passwords must be at least 14 characters. Password managers are provided to all
employees. Sharing credentials is a reportable security incident. Service
accounts use rotated secrets stored in the central vault.

## Data Classification
Data is classified as Public, Internal, Confidential, or Restricted. Restricted
data (customer PII, financial records, trade secrets) may only be processed in
approved systems and never pasted into external AI tools without a signed DPA
and explicit data-protection approval.

## Incident Reporting
Suspected security incidents must be reported within 1 hour to the security
operations team. Do not attempt to investigate on your own. Preserve evidence,
disconnect affected devices from the network, and file a security_incident
ticket with priority critical.
