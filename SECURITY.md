# Security

## Version scope

The initial package version is **0.1.0**. Security review and fixes target the current default branch and the 0.1.x line. There is no guaranteed response-time or support agreement.

## Report privately

Use [GitHub private vulnerability reporting](https://github.com/dkupratis-debug/junit-triage/security/advisories/new) to send a private report, or choose **Security → Report a vulnerability** in this repository. Private reporting was enabled and checked on 20 December 2026.

If that private reporting option is unavailable, do not put sensitive exploit details, credentials, real reports or customer data into a public issue. Wait until the maintainer provides a private reporting channel. No alternate email address is designated here.

A useful report states the package version, Python version, operating system, expected and actual behavior, and a minimal synthetic reproduction. Remove unrelated data and credentials.

## Input and output boundaries

- `defusedxml` rejects DTDs, entity declarations and external references. Explicit local files are read within documented per-file size, element, nesting and metadata-label limits. A per-invocation metadata budget limits repeated identifiers and suite paths before rendering.
- Failure bodies/messages, stdout, stderr, arbitrary properties and full input paths are omitted from summaries. **Source basenames, suite/class/case names and exception types remain visible.** This is not a complete secret-redaction tool.
- Review retained metadata before sharing a summary. Do not assume that successful parsing proves an input harmless, a test run complete, or all intended tests passed.
- Keep fixtures fictional. Never commit real customer reports, employer-confidential examples, passwords or tokens to this repository.
- The CLI performs no upload, URL fetch, report comparison or scheduled background activity. Installing dependencies is a separate package-manager operation.

See [README.md](README.md) for limits, supported XML behavior and known omissions.
