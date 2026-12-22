# Security policy

## Reporting a vulnerability

Please report security issues privately through GitHub's
[private vulnerability reporting](https://docs.github.com/en/code-security/security-advisories/guidance-on-reporting-and-writing-information-about-vulnerabilities/privately-reporting-a-security-vulnerability)
on this repository. Do not open a public issue.

Include the affected version or commit, the steps to reproduce, and the impact you expect.
I aim to acknowledge a report within five working days.

## Scope

In scope: the hub API, the execution gateway, the policy engine, tenant isolation, credential
handling, outbound request protection (SSRF) and the bundled GitHub and PostgreSQL MCP servers.

Out of scope: the development identity provider in `apps/dev_idp` (it is not meant to be deployed),
and findings that need an already compromised host or database superuser.

## Design notes

The threat model and the controls behind each threat are in
[docs/security/threat-model.md](docs/security/threat-model.md).
