# Security policy

## Supported versions

Only the latest published version of the demo is covered. Fixes are published as a new version.

## Reporting a vulnerability

Use GitHub's private reporting: open the Security tab of the repository, choose "Report a vulnerability", or go directly to
<https://github.com/zedach/llm-gateway-ducklake-demo/security/advisories/new>.

Do not report a vulnerability in a public issue or a pull request.

Describe what you found, the version or commit, and the steps to reproduce it.

## Out of scope

- The demo logins, tokens, keys and ports are documented defaults for a local run, listed in the README and in `.env.example`. Their presence is not a vulnerability.
- The stack is a demo and is not meant for production. What a production setup needs (single sign-on, signing keys, TLS, tenants) is in [docs/guide/production.md](docs/guide/production.md). Missing hardening that this guide already lists is not a vulnerability either.

## Vulnerabilities in other projects

A vulnerability in a project the demo uses belongs to that project. For Quack on Demand, read its `SECURITY.md` and use its private reporting at <https://github.com/starlake-ai/qod>. Do the same for Starflow, litellm-ducklake-sink, LiteLLM and Superset.
