# Security Policy

## Supported versions

Bombarda has not been released yet. Until `v0.1.0`, only the `main` branch is supported. A version table will be added with the first release.

## Reporting a vulnerability

**Do not open a public issue for security problems.**

Report vulnerabilities privately through GitHub: open the repository's **Security** tab and choose **Report a vulnerability**. Include:

- a description of the issue and its impact;
- the steps, input files (for example a crafted APK) or configuration needed to reproduce it;
- the Bombarda commit or version and your environment (OS, Python version, device or emulator).

Bombarda is maintained on a volunteer basis. You can expect an acknowledgement within 7 days and a first assessment within 30 days. Fixes are disclosed in a coordinated way: the advisory is published once a fix is available, and reporters are credited unless they prefer otherwise.

## Scope

In scope — vulnerabilities in Bombarda itself, for example:

- code execution or path traversal triggered by a crafted APK, split package, mapping file or source tree given to Bombarda;
- credentials, API keys or personal data leaking into logs, reports or requests sent to LLM providers;
- commands executed on the host or on the device beyond what the selected options require;
- weaknesses in the safety controls (`--polite`, app pinning, system package blocklist, temperature monitor).

Out of scope:

- crashes or vulnerabilities that Bombarda finds in the apps under test: report them to the owner of that app;
- use of Bombarda against apps or services without authorization: see the disclaimer in the [README](README.md).
