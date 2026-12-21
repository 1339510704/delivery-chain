# [Feature Request] Provide an offline CLI for SkillHub SKILL.md spec validation

### Background

We are developing an Agent demo for the openJiuwen Innovation Contest. Our Skill package
follows the WorkSwarm `SKILL.md` convention (YAML frontmatter with `name` and `description`,
plus structured Markdown body).

During local development we wanted to validate the SKILL.md spec before integrating with
the full SkillHub service. The full Hub requires MySQL and MinIO, which is heavy for a
local demo and for CI.

### What we did

We implemented a minimal local validator that checks:

- frontmatter delimiters present
- `name` field present and non-empty
- `description` field present and non-empty
- engine/convention declared

It is enough for local verification, but it is our own reimplementation of a convention
that the community already owns.

### Request

Could the SkillHub component provide an offline validation CLI, for example:

```
jiuwen-skill validate ./SKILL.md
```

that returns a structured result (`valid`, missing fields, warnings) without requiring
MySQL / MinIO? This would help:

1. local development and unit tests
2. CI pipelines that only validate skill metadata
3. contest demos that run on a single machine

### Additional context

We are happy to contribute a PR for this CLI if the maintainers agree on the interface.
