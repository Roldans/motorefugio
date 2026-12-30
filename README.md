# MotoRefugio

A free host network for motorcyclists travelling in Spain and Italy. A host offers a sofa, a room or space for a tent at home; a traveller finds a host along the route and asks to stay for a night or two. Nobody pays anything and the site never handles money.

**Status:** MVP in development. Not deployed and not open to the public.

## Principles

Privacy by default, no tracking, data kept in the EU, retention enforced by code, human moderation and adults only. The full rules are in the [project constitution](.specify/memory/constitution.md).

## Documentation

The project is specified with [Spec Kit](https://github.com/github/spec-kit):

- [Specification](specs/001-host-network-v1/spec.md)
- [Technical plan](specs/001-host-network-v1/plan.md)
- [Data model](specs/001-host-network-v1/data-model.md)
- [Tasks](specs/001-host-network-v1/tasks.md)
- [Local setup](specs/001-host-network-v1/quickstart.md)

## Scope

MotoRefugio is local-only for now: it is not deployed and not open to the public. Everything runs on the maintainer's machine and in CI, and only synthetic data is used, never real people's data.

## Getting started

Follow the [local setup guide](specs/001-host-network-v1/quickstart.md).

Enable the pre-push hook once per clone. It runs the repository scan before every push:

```
git config core.hooksPath .githooks
```

Run the secret and personal-data scan by hand:

```
sh scripts/repo-scan.sh
pwsh scripts/repo-scan.ps1
```

`repo-scan.sh` needs GNU tools (Git Bash on Windows, Linux); on macOS use `pwsh scripts/repo-scan.ps1`.

Both exit 0 when clean, 1 on findings and 2 on an internal error. They print only the file, line and rule, never the matched value. [gitleaks](https://github.com/gitleaks/gitleaks) is optional locally (a warning is shown and the project rules still run) and required in CI.

Account security: see the [MFA checklist](docs/mfa-checklist.md).

## Stack

C# on .NET 10 with ASP.NET Core Razor Pages, Entity Framework Core and PostgreSQL.

## License

[GNU Affero General Public License v3.0](LICENSE).
