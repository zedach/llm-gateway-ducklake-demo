# Contributing

This is a demo of an LLM gateway writing to DuckLake. It accepts:

- fixes for something that does not run as the README or the guide says;
- clarifications and corrections in the documentation;
- new scenarios that fit the existing ones (a traffic profile, a notebook, a dashboard query).

For a larger change, open an issue first and describe what you want to change and why.

## How a contribution reaches the repository

This repository is published as snapshots: a version is one public commit, produced from a working repository. A pull request opened here is therefore not merged as it stands. It is taken into the working repository, tested there, and published with the next version. The author is credited in that commit with a `Co-Authored-By` line, and the pull request is closed with a link to the version.

Issues and pull requests are both welcome. Expect the pull request to stay open until the next version is out.

## Running the tests

The unit tests need only Python and [uv](https://docs.astral.sh/uv/):

```bash
uv sync --frozen
uv run pytest tests/unit -q
```

The full suite needs the stack running. Follow `.github/workflows/smoke.yml`:

```bash
docker compose up -d
docker compose wait superset-init
uv run pytest tests -v
docker compose down -v
```

A full run takes about 15 minutes and about 13 GB of disk for the images.

## Writing rules

- Write in English, in plain and factual sentences.
- Every number and every claim comes from a command you ran, a test or a file in the repository. Mark any example you did not run.
- Name the version a claim about a product holds for.
- No marketing words, and no mention of any event, client or employer.
- Do not put personal data (names, e-mail addresses) in committed files.

## Problems that belong to another project

This demo assembles other projects. If the problem is in one of them, report it there:

- Quack on Demand: <https://github.com/starlake-ai/qod>
- Starflow: <https://github.com/starlake-ai/starflow>
- litellm-ducklake-sink: <https://github.com/starlake-ai/litellm-ducklake-sink>
- LiteLLM and Apache Superset: their own issue trackers.

If you are not sure where the problem is, open an issue here and describe what you ran. For a security problem, see [SECURITY.md](SECURITY.md).

By contributing, you agree that your contribution is licensed under the [Apache 2.0 license](LICENSE) of this repository, and that you will follow the [Code of Conduct](CODE_OF_CONDUCT.md).
