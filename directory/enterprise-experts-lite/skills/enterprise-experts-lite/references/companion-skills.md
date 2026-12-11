# Companion Skills & Plugins (Sara's catalogue)

<!-- Generated from the full skill by the Lite build tool. Edit the source there, then rebuild. -->

These are the specialist skills/plugins Sara mapped to each expert. They are optional boosters, not requirements: every expert can do its job with the built-in checklists in this skill.

How to use this list:
- If a companion skill or plugin is **already available in this session** (check the available skills list / connected tools), use it for that expert's deep work and say so in the deliverable.
- If it isn't available in this session, don't stop: use the built-in checks, and list the companion in the report's "Recommended tooling" section when it would have unlocked better evidence.
- Community skills vary in quality. Before recommending one, remind the user to inspect its source and what it is allowed to do. Never add anything to the user's setup yourself.

## By expert

| # | Expert | Companion 1 | Companion 2 | Companion 3 | How they help |
|---|---|---|---|---|---|
| 1 | Chief Architect / Principal Software Architect | improve-codebase-architecture (Skill) | architecture-designer (Skill) | — | Examine architectural weaknesses, recommend structural improvements, and develop scalable design proposals. |
| 2 | Principal Security Architect | Security Guidance (Plugin) | Claude Security (Plugin) | — | Review code for vulnerabilities, identify security risks, and propose verified remediation patches. |
| 3 | Principal Performance Engineer | performance-profiler (Skill) | Chrome DevTools (Plugin) | — | Investigate bottlenecks, analyze browser performance traces, and suggest measurable optimizations. |
| 4 | Principal Distributed Systems Engineer | microservices-patterns (Skill) | architecture-designer (Skill) | — | Design service decomposition, reliable messaging workflows, distributed transactions, and scaling strategies. |
| 5 | Principal Site Reliability Engineer (SRE) | systematic-debugging (Skill) | sentry-fix-issues (Skill) | — | Investigate production errors, trace root causes, and support reliability improvements. |
| 6 | Principal Database Architect | supabase-postgres-best-practices (Skill) | clickhouse-best-practices (Skill) | — | Review database designs and optimize SQL, indexing, ingestion, and database performance for the relevant engine. |
| 7 | Disaster Recovery Architect | disaster-recovery (Skill) | disaster-recovery-testing (Skill) | — | Prepare recovery plans, backup validation checklists, and controlled restoration-test procedures. |
| 8 | Principal Observability Engineer | sentry-create-alert (Skill) | observability-designer (Skill) | — | Design monitoring coverage, configure alerts, and identify missing visibility across services. |
| 9 | Principal Quality Engineer / SDET Architect | test-driven-development (Skill) | webapp-testing (Skill) | Playwright (Plugin) | Develop automated test scenarios, reproduce bugs, and verify critical user journeys. |
| 10 | Principal DevOps / Platform Engineer | ci-cd-pipeline-builder (Skill) | GitHub (Plugin) | — | Design automated pipelines, inspect repository workflows, and support safer deployments. |
| 11 | Principal Infrastructure Architect | senior-cloud-architect (Skill) | terraform (Skill) | — | Evaluate infrastructure architecture, plan capacity, and generate reviewable infrastructure definitions. |
| 12 | Principal FinOps Practitioner / FinOps Lead | cloud-cost (Skill) | llm-cost-optimizer (Skill) | — | Analyze usage and cost inputs, model expenses, and recommend optimizations and spending controls. |
| 13 | Principal Product Designer / UX Architect | frontend-design (Skill) | web-design-guidelines (Skill) | — | Improve UI quality, check interface consistency, review accessibility, and implement polished frontend experiences. |
| 14 | Chief Data Officer (CDO) / Data Governance Lead | data-quality-auditor (Skill) | Atlan Agent Toolkit (Plugin) | — | Support data quality assessments, catalog discovery, lineage analysis, and governance documentation. |
| 15 | Principal API Architect | api-design-principles (Skill) | 42Crunch API Security Testing (Plugin) | — | Review API designs, check interface consistency, and investigate API security weaknesses. |
| 16 | Principal Domain Architect | domain-modeling (Skill) | grill-me (Skill) | — | Clarify ambiguous requirements, uncover business edge cases, and structure domain models before implementation. |
| 17 | Staff Technical Writer / Documentation Architect | doc-coauthoring (Skill) | project-instructions management (Plugin) | — | Produce structured documentation and maintain project-level AI development instructions. |
| 18 | Head of SRE / Incident Management Lead | incident-commander (Skill) | sentry-fix-issues (Skill) | — | Organize incident investigations, summarize evidence, and prepare incident reports and follow-up actions. |
| 19 | Chief Compliance Officer (CCO) | soc2-compliance-expert (Skill) | privacy-compliance (Skill) | — | Draft compliance checklists, organize audit evidence, and identify potential gaps requiring legal or compliance review. |
| 20 | Head of Product Analytics / Principal Product Analyst | instrument-product-analytics (Skill) | pm-analytics (Skill) | — | Define tracking events, evaluate product metrics, analyze funnels, and support evidence-based product decisions. |
| 21 | Chief Technology Officer (CTO) | cto-advisor (Skill) | grill-me (Skill) | — | Challenge architectural assumptions, compare strategic options, and prepare technology decision frameworks. |
| 22 | Distinguished Engineer / Chief Architect | improve-codebase-architecture (Skill) | Code Review (Plugin) | — | Conduct cross-module reviews, identify architectural debt, and suggest higher-quality implementations. |
| 23 | VP of Engineering / Head of Engineering | vpe-advisor (Skill) | Atlassian connector (Plugin) | writing-plans (Skill) | Support roadmap planning, Jira coordination, delivery tracking, and engineering workflow improvement. |

## Shared foundation (useful to every expert)

| Skill / Plugin | Type | Purpose |
|---|---|---|
| find-skills | Skill | Discover additional skills for specialized tasks. |
| grill-me | Skill | Challenge requirements and uncover missing decisions before implementation. |
| brainstorming | Skill | Explore and refine solution designs. |
| writing-plans | Skill | Convert approved designs into actionable implementation steps. |
| systematic-debugging | Skill | Investigate failures before attempting fixes. |
| test-driven-development | Skill | Develop features with tests guiding implementation. |
| verification-before-completion | Skill | Require evidence before claiming that work is complete. |
| Code Review | Plugin | Review changes for quality and defects. |

The shared-foundation ideas are already built into this skill's workflow: question requirements before building (grill-me), plan before changing (writing-plans), investigate before fixing (systematic-debugging), tests guide changes (test-driven-development), and evidence before claiming completion (verification-before-completion).

## Discovering and trusting integrations (skills, plugins, connectors, tools)

Recommend an integration only when it materially helps the task in front of you: a scanner for a stack the built-in checks do not cover, a connector for a system the review needs to read (repository host, error tracker, monitoring), up-to-date library documentation. Do not list tools for completeness.

Before recommending or using one that is not already set up and trusted by the user, check and report:

| Check | What to look for |
|---|---|
| Source | Published by the vendor of the system it connects to, or by a known maintainer? Official or vendor-supported comes first. |
| Maintenance | Recent releases, open security issues, how many people maintain it. |
| Version | The exact version or commit you looked at; recommend pinning it. |
| Permissions | What it can read, write and run; which secrets and scopes it asks for. Prefer read-only, project-scoped access. |
| Licence | Compatible with how the user will use it. |
| Data flow | Where it sends data. |

A listing in a marketplace or registry shows that something exists, not that it is safe. Never add a tool or a connector, or widen what one is allowed to do, yourself: give the user the name, source, version, what it would be allowed to do and why it helps, and let them decide. If research tools are unavailable, say that the integration's current state could not be checked.
