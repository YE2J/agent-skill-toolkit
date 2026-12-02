# Ontology / semantic-layer / knowledge-graph landscape — what maps to this user

Use when the user asks "are there other ontology (or semantic-layer / knowledge-graph) projects that fit us".
Refresh the field with `scripts/gh_repo_sweep.py` first; never quote star counts from this file — they drift.

## The user's actual gap

A local SQLite quant DB (multi-GB, many tables) plus a document corpus (books, broker reports, announcements),
and an agent that has to guess what those tables and fields mean. That is a **data-semantics gap** —
tables, grain, units, 口径, read-only query templates — not an ontology-theory gap. Say this out loud in the
verdict: it reframes the whole category, and it prices the self-built option (a semantic-layer file plus a
local skill) against every install.

## Three buckets, three different answers

| Bucket | What it gives | Fit test |
|---|---|---|
| **Semantic layer / text-to-SQL over your own DB** | Agent stops guessing schemas: approved metrics, joinable columns, read-only SQL | Only worth it if it accepts **SQLite/DuckDB** and needs **no Docker and no warehouse** |
| **Graph RAG / agent memory over your documents** | Entity-relation retrieval across reports/books | Only incremental if it beats the already-installed memory provider + LLM wiki; check for direct overlap before ranking |
| **Ontology engineering proper (OWL/RDF, editors, accelerators, industry vocabularies)** | Formal modelling, validation, reasoning | Almost always a reference read, not an install — infra-heavy, enterprise- or academia-scoped, no A-share mapping |

## Elimination rules that do the real work

1. **Docker/compose requirement** kills every self-hosted BI/text-to-SQL platform on a machine with no daemon — probe `docker info` before ranking, and treat absence as elimination, not as a caveat.
2. **Foreign LLM backend** kills agent-oriented data-context tools whose own LLM calls go through a local Claude Code / Codex session or an Anthropic/Vertex key. Tools marketed at coding-agent users routinely assume that auth; grep the README backend section for the provider list.
3. **Warehouse assumption** (dbt/MetricFlow, MDX/OLAP, "sits on top of your warehouse") — the user's system is SQLite + pandas, not a warehouse.
4. **Cloud-provisioning stacks** (CDK/Java/Gradle + a cloud account, Python version floor above the system interpreter) are reference-only: read the architecture, do not attempt the quickstart.
5. **Overlap with installed capability** — memory providers, LLM wiki, book/document pipelines, code-intelligence MCP servers. Overlap is a rejection even at tens of thousands of stars; the installed thing is already integrated and battle-tested.
6. **Curated `awesome-*` lists and note-taking apps are not projects to install** — they are discovery surfaces; note them as such instead of evaluating them.

## Verdict shape for this category

Answer with: one-line conclusion → the sweep methodology and the local probe evidence → a shortlist table capped at ~3 (star/activity, what it is, fit, 「我的倾向」) → a one-line-each rejection table for everything else → numbered next steps with the recommendation first and a stated default.

Always separate what was **judged from README/API metadata** from what was **actually installed and run**. In this category the honest common outcome is:

> One candidate is genuinely runnable with the keys on hand (pure pip / npm CLI, OpenAI-compatible LLM endpoint),
> one is a zero-risk learning tool, one is the best conceptual fit but blocked by a prerequisite,
> and the cheapest real fix is a self-built semantic-layer file for the user's own DB.

## Reference reading worth doing without deploying

Architecture ideas that transfer even when the project itself cannot run here — ingest/scan → model → serve-MCP layering,
"every field traceable to observed evidence" (no invented grain or enum values), and read-only-by-design query
compilation. Carry those principles into the self-built semantic layer instead of installing the platform.
