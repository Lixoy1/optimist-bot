# NOCTURNE Knowledge Ontology and Domain Integrity

Status: implementation contract / phase 2 design  
Base: `feature/nocturne-domain-routing`  
Core v2 schema: version 5  
Knowledge package snapshot inspected: 2026-12-18 (847 facts, 496 entities, 139 source-registry records, 114 relations)

## 1. Purpose and non-goals

The domain router introduced in PR #42 chooses the game mode before retrieval. This document defines the data contract needed to make that decision durable and enforceable inside the knowledge graph.

The ontology must prevent four classes of error:

1. **Cross-mode leakage:** a rule from Arena is used to answer Rite of War.
2. **Type confusion:** a player guild role is described as a Warden class.
3. **Attribute substitution:** Power, Strength and Dominance are treated as synonyms.
4. **Evidence inflation:** a source that mentions a mechanic is treated as proof of every claim in that source.

This phase creates additive schema only. It does not automatically classify legacy facts, rewrite the package, enable formula execution, change the production database, or alter the VPS.

## 2. Domain model

A domain is a scoped area of game behavior, not a keyword bucket.

### 2.1 Hierarchy

The registry supports five domain types:

- `root`: root of the game ontology.
- `category`: broad subsystem grouping.
- `mode`: independently playable mode or activity.
- `subsystem`: a coherent mechanic inside a larger system.
- `feature`: a narrow feature with its own rules/rewards.

A fact may have one primary domain and zero or more secondary domains. A secondary link means the fact is genuinely relevant to both domains, not merely that the same character or resource appears in both.

### 2.2 Seeded domains

The initial registry includes:

| Domain ID | Type | Parent |
|---|---|---|
| game_systems | root | — |
| warden_system | category | game_systems |
| warden_roster | subsystem | warden_system |
| warden_talents | subsystem | warden_system |
| warden_attributes | subsystem | warden_system |
| guild_system | category | game_systems |
| guild_management | subsystem | guild_system |
| rite_of_war | mode | guild_system |
| guild_economy | subsystem | guild_system |
| competitive_modes | category | game_systems |
| arena | mode | competitive_modes |
| league | mode | competitive_modes |
| fishing | mode | game_systems |
| bloodtide | mode | game_systems |
| underworld | mode | game_systems |
| exploration | mode | game_systems |
| masquerade | mode | game_systems |
| conclave | mode | game_systems |
| courtyard | mode | game_systems |
| familiars | mode | game_systems |
| events_rankings | category | game_systems |
| resources_economy | category | game_systems |
| family_system | category | game_systems |
| heirs | subsystem | family_system |
| marriage | subsystem | family_system |
| lover_relationships | subsystem | family_system |
| lover_lodge | feature | family_system |
| treasury_museum | mode | game_systems |
| sinistria | category | game_systems |
| wild_hunt | mode | game_systems |
| catacombs | mode | game_systems |
| ghost_hunting | mode | game_systems |

This is a starter taxonomy, not a claim that every listed system is fully researched. New domains can be added without changing existing IDs. Domain IDs are immutable identifiers; display names and aliases may evolve.

### 2.3 Domain aliases

Aliases resolve names such as `Война гильдий`, `Rite of War`, `RoW`, `ГВГ` to a canonical domain.

Aliases are language-aware and may be unresolved or deprecated. A short ambiguous alias must not independently force a route. For example, `ГВГ` is weaker than an explicit `Rite of War` or `Война гильдий` phrase and should require guild-war context.

Alias matching is a routing hint, never evidence that a mechanic is true.

## 3. Entity identity versus domain participation

An entity is globally identified once. Domain links describe where/how it participates.

Example: Warden Carmilla remains one `warden` entity. It may participate in Arena, Rite of War, Bloodtide and Fishing. This must not create four duplicate Carmilla records.

`entity_domain_links.relationship_type` is deliberately explicit:

- `belongs_to`: entity is structurally part of a domain.
- `participates_in`: entity can be used/participate in that mode.
- `governed_by`: rules for the entity are defined by the domain.
- `appears_in`: the entity is present in a domain, without implying a gameplay effect.
- `unlocks`: an entity unlocks a domain/feature.
- `affects`: an entity or system affects another domain.
- `rewards_from`: an entity/resource is obtained from a domain.
- `references`: contextual mention only.

A participation link does not transfer mechanics. A Warden participating in Arena and Rite of War does not mean Arena combat rules apply to Rite of War.

## 4. Facts, relations and evidence: separate scope links

The migration adds three version-aware link registries:

- `fact_domain_links`: which domain a specific fact version belongs to.
- `relation_domain_links`: which domain a specific relation version belongs to.
- `evidence_domain_links`: which domain(s) a specific evidence snapshot actually supports, contradicts, qualifies or merely contextualizes.

The fact/relation tables use composite foreign keys to the exact version. When a fact changes, its new version must be classified independently. Old classification is not silently copied if the claim meaning changed.

### 4.1 Scope roles

For facts and relations:

- `primary`: the domain whose rule the claim describes.
- `secondary`: another domain genuinely governed by the same claim.
- `context_only`: relevant background, not a rule for this domain.

For evidence:

- `primary`: the section is primarily about this domain.
- `supports`: evidence supports a claim in this domain.
- `contradicts`: evidence contradicts a claim in this domain.
- `qualifies`: evidence narrows the claim or adds conditions.
- `context_only`: the section mentions the domain but is not evidence for a rule.

Only one primary domain is allowed per fact version and relation version. A fact with no reviewed primary domain remains unclassified and must not enter strict domain-specific retrieval.

### 4.2 Classification methods

Each fact/relation assignment records how it was made:

- `manual`: reviewed by a human.
- `source_section`: assigned from a precisely located source section.
- `reviewed_rule`: assigned by a deterministic rule that has been tested and approved.
- `imported_metadata`: explicit metadata from an upstream package.
- `heuristic`: model or keyword suggestion; never trusted automatically.

A heuristic classification is a review candidate, not an accepted fact. The schema deliberately defaults to `unreviewed`.

## 5. Evidence integrity contract

Evidence belongs to a source snapshot and a locator. It is not equivalent to the entire source document.

For every important claim, the expert should be able to trace:

`answer statement -> fact/version -> domain link -> evidence/stance -> source snapshot -> source URL + locator + game version`

The validator must reject or downgrade a claim when:

- no evidence link exists;
- evidence is only `context_only`;
- evidence is from a different domain without an explicit cross-domain relation;
- the evidence contradicts the fact and no conflict resolution exists;
- the source is outdated for a time-sensitive mechanic;
- the claim is stronger or more precise than the evidence excerpt.

A source can be multi-domain. A single evidence excerpt should be narrow enough to show what it actually supports. Split mixed documents into section-level evidence snapshots where possible and preserve the original source ID.

## 6. Cross-domain boundaries

Domain isolation is the default. Cross-domain use requires an explicit bridge, not shared vocabulary.

Examples:

| Shared concept | Safe interpretation | Unsafe inference |
|---|---|---|
| Warden | Same character can appear in multiple modes | Same team rules apply in all modes |
| Power | Use where a mode-specific source ties it to an outcome | Power equals Dominance or Strength |
| Guild | Organization may participate in several activities | Every guild activity shares one battle system |
| Reward | A mode can award a resource used elsewhere | The receiving mode's rules govern how it is earned |
| Team | A collection of Wardens or players, depending on type | Every 'team of five' means the same mechanic |

A comparison request may retrieve multiple domains, but it must build separate evidence bundles per domain and compare only explicitly comparable concepts. It must not merge both modes into one blended rule set.

## 7. Canonical entity types

The entity registry must distinguish at least:

- `player`
- `guild`
- `guild_member_role`
- `warden`
- `warden_team`
- `game_mode`
- `stat`
- `resource`
- `map_object`
- `reward`
- `lover`
- `heir`
- `familiar`
- `event`
- `location`
- `building`
- `item`

Critical Rite of War rule: `Dominator`, `Sentinel`, `Striker` and `Reaper` describe guild-member roles in the referenced community guide. They are not Warden classes. A Warden team is a collection of Warden entities; a guild role is assigned to a player. These types must never be unified because their names look combat-related.

## 8. Attribute ontology

Attributes must be represented as typed entities or canonical stat identifiers, not free-form interchangeable words.

Initial protected identifiers:

- `dominance`: Dominance / Господство.
- `power`: Power / Боевая мощь, only as defined by a specific game context.
- `strength`: Strength / Сила.
- `arena_skill`: Arena Skills.
- `arena_buff`: Arena Buffs.
- `guild_ranking_points`: Guild Ranking points.

Each fact that describes an attribute's effect should specify:
- `stat_id` (to be added to the package contract in the next importer revision);
- `domain_id` through the fact-domain link;
- `effect_target` (team HP, damage, score, reward, eligibility, etc.);
- `effect_kind` (increases, decreases, gates, ranks, consumes, unlocks);
- exact conditions and scope.

Do not infer an equation between stats from similar wording or correlated values.

## 9. Versioning and conflicts

The existing Core v2 fact-version model remains authoritative. Domain links attach to fact versions, not just fact IDs.

When a new game update changes a mechanic:
1. Preserve the old fact version.
2. Create a new fact version with its own evidence.
3. Set `valid_from` / `valid_until` only when supported.
4. Link old and new claims with `supersedes` or `refines` as appropriate.
5. Keep unresolved contradictions in the existing `conflicts` registry.
6. Mark the old claim `outdated` only when evidence supports that status.

A patch note proves only what it explicitly states. It must not be used to fill in missing combat formulas, limits or timings.

## 10. Retrieval contract

The future retrieval pipeline should be deterministic and staged:

1. **Intent parsing:** identify question type (definition, how-to, comparison, calculation, recommendation, current status).
2. **Domain resolution:** current message > recent explicit user topic for a true follow-up > clarification. Never use distant chat history to guess.
3. **Entity resolution:** resolve aliases and entity types; if ambiguous, preserve candidates.
4. **Domain filtering:** retrieve only reviewed fact/relation links for the selected domain(s).
5. **Evidence filtering:** require supporting evidence from the same domain or an explicit bridge.
6. **Version filtering:** prefer current valid facts; retain historical facts for version comparisons.
7. **Semantic validation:** check subject, predicate, stat, effect target, conditions, units and domain.
8. **Answer planning:** separate confirmed mechanics, community strategy, observation and inference.
9. **Response generation:** answer the exact question, then explain limitations that affect the recommendation.
10. **Post-generation audit:** every specific mechanic/number must map back to evidence.

Strict retrieval must fail closed: if there are no reviewed domain links, return a knowledge gap or ask a focused clarification. Do not silently fall back to keyword-only facts from other domains.

## 11. Semantic validator: minimum rules

The validator should return structured violations, not just a single confidence score.

Initial rule families:

- `DOMAIN_MISMATCH`: fact/evidence domain does not match the query domain.
- `UNCLASSIFIED_FACT`: fact has no reviewed primary domain.
- `ENTITY_TYPE_MISMATCH`: player role used as Warden class, resource as stat, etc.
- `STAT_SUBSTITUTION`: Power/Strength/Dominance substituted without an explicit equivalence fact.
- `UNSUPPORTED_NUMBER`: numeric claim has no evidence in the selected domain.
- `UNSUPPORTED_CAUSALITY`: correlation or co-occurrence presented as a mechanic.
- `VERSION_STALE`: fact is outside the requested/current game version.
- `EVIDENCE_CONFLICT`: supporting and contradicting evidence are unresolved.
- `CONDITION_DROPPED`: answer omits a condition that limits the fact.
- `SCOPE_EXPANSION`: source supports one character/server/event, answer generalizes to all.
- `FORECAST_AS_LIVE`: historical forecast described as current schedule.
- `COMMUNITY_AS_OFFICIAL`: community source promoted to official status.

Hard errors block the claim. Warnings require explicit qualification. A model-generated explanation cannot override a hard validator error.

## 12. Migration and rollout policy

Migrations 003, 004 and 005 are additive. Migration 003 seeds the canonical domain registry and a small set of unambiguous aliases. Migration 004 separates the Dark Lake Temple umbrella system from the Fishing child activity and the Bulk Redeem feature. Migration 005 separates Events from Rankings and deprecates the old combined `events_rankings` category without deleting it.

The former Fishing alias for the Dark Lake Temple umbrella name and the combined Events/Rankings domain are retained as deprecated records rather than deleted. No existing fact assignment is silently rewritten.

None of these migrations tags the 847 existing facts. This is intentional: bulk keyword assignment would create a false sense of completeness.

Recommended rollout:

**Phase A — Schema (this branch)**
- install migrations 003, 004 and 005 in a disposable database;
- verify foreign keys, indexes, seed rows, parent links, alias deprecation and checksum behavior;
- verify migration 1, 2, 3 and 4 checksums remain unchanged;
- keep automatic production migration disabled.

**Phase B — Package contract**
- extend `facts.json` and `relations.json` with explicit `domain_assignments`;
- add section-level evidence locators and evidence-domain scope;
- add `stat_id`, typed effect target and conditions where applicable;
- keep old package fields readable during transition.

**Phase C — Audit and classification**
- produce a report for every one of the 847 facts: proposed primary domain, secondary domains, confidence, rationale, evidence locator, review status;
- classify high-impact and frequently queried mechanics first;
- keep ambiguous and cross-domain claims in quarantine;
- never convert `heuristic` into `reviewed` automatically.

**Phase D — Import**
- dry-run package validation;
- report unclassified facts, missing evidence, invalid aliases, unresolved entities and domain mismatches;
- import reviewed assignments transactionally;
- compare counts and hashes before/after;
- verify no existing fact/source/evidence rows were deleted or overwritten.

**Phase E — Runtime**
- update Core v2 retrieval to require domain links for strict mode queries;
- expose validator violations to the expert response planner;
- add dialogue tests for topic switching, follow-ups and cross-domain comparisons;
- enable only after parity tests pass.

**Phase F — Production**
- take a WAL-safe SQLite backup;
- inspect the installed schema version and checksums;
- apply only through the approved migration path;
- leave systemd/VPS untouched until a separate deployment decision.

## 13. Acceptance criteria

The ontology stage is complete only when:

- migrations 003, 004 and 005 are repeatable and checksum-pinned;
- all seeded domains have valid parent links;
- Events and Rankings are separate active domains; the old combined category is deprecated;
- the audit's canonical domain ID set matches the SQL-seeded registry;
- domain aliases are language-aware, ambiguity-safe and can be deprecated without deleting history;
- one entity can participate in multiple domains without duplication;
- fact/relation domain links reference exact versions;
- one fact version cannot have two primary domains;
- evidence can be linked to more than one domain with distinct stances/locators;
- unreviewed/heuristic assignments are excluded from strict retrieval;
- legacy rows remain unchanged until explicitly classified;
- importer dry-run reports every unclassified fact and every evidence gap;
- no cross-domain claim can pass the semantic validator without an explicit bridge.

## 14. Dark Lake Temple: umbrella system and child activities

Dark Lake Temple is not synonymous with Fishing. The package contains an explicit bulk-redeem feature in the same system, so the ontology models:

- `dark_lake_temple`: umbrella category.
- `fishing`: child activity under Dark Lake Temple.
- `dark_lake_bulk_redeem`: separate child feature.

Migration 004 retires the old `Dark Lake Temple -> fishing` alias mapping and creates the canonical umbrella alias. The audit has corresponding rules: a Bulk Redeem claim may be primarily assigned to the feature and secondarily scoped to the umbrella; a generic Dark Lake Temple mention alone is only a weak signal and cannot be auto-assigned to Fishing.

This is an example of a general modelling rule: when one game screen or named system contains multiple activities, model the parent system separately from each activity and feature.


## 15. Events and Rankings are separate domains

Events and Rankings are not one mechanic. An event has its own lifecycle, availability window, participation rules, currencies and reward logic. A ranking defines scoring categories, eligible actions, point accumulation, tie-breaks and leaderboard placement. A single event may contribute to a ranking, but that does not make the two systems interchangeable.

Migration 005 adds separate `events` and `rankings` categories and marks the combined `events_rankings` domain as deprecated. The audit uses explicit event names and entity types (`event`) to suggest the Events domain; ranking names, leaderboard terminology, ranking categories and `ranking` entity types suggest the Rankings domain.

When one event awards ranking points, the event's mechanic may be primary and Rankings a secondary scope, or the reverse when the fact is specifically about the scoring/leaderboard rule. The relationship must be grounded in the claim and evidence, not merely inferred from the fact that both words appear in the same paragraph.

## 16. Read-only domain audit prototype

The first audit utility is implemented at `nocturne/core_v2/domain_audit.py`.

Run it from the repository root:

```bash
python -m nocturne.core_v2.domain_audit \
  --package ./nocturne/data/knowledge_base \
  --output-dir ./artifacts/domain-audit
```

It creates:

- `audit_summary.json`: package counts, manifest mismatches, assignment distribution and review flags.
- `fact_domain_audit.jsonl` and `fact_domain_audit.csv`: one review row per fact.
- `relation_domain_audit.jsonl` and `relation_domain_audit.csv`: one review row per relation.

The CSV files use UTF-8 with BOM for spreadsheet compatibility. JSONL preserves nested values and is the machine-readable review source.

Every proposed assignment has `classification_method=heuristic` and `review_status=unreviewed`. The classifier uses explicit domain phrases, fact category, resolved subject entity/type and narrow terminology rules. Its score is an ordering signal, not a probability. A strong unambiguous lead is reported as `proposed`; competing leads as `ambiguous`; a single weak hint as `weak_signal`; and no useful signal as `unclassified`. Only `proposed` has a `primary_candidate`, and even that is not an accepted domain assignment. No candidate becomes a reviewed domain link automatically.

The audit flags unresolved subject entities, missing/unknown source IDs, multi-stat terminology, ambiguous domain candidates, possible cross-domain claims and records with no usable domain signal. It uses subject, predicate, value, category, entity type and canonical/localized entity aliases. Editorial `comment` fields are deliberately excluded from classification signals: caveats such as "do not confuse this with Lover relationships" must not create a positive Lover-domain match. Comments remain visible in the review report. Facts currently store source IDs but do not provide precise section locators for every source; the report therefore records `evidence_locator_available=false` rather than pretending that a source-level citation is a claim-level excerpt.

Entity identifiers are normalized for matching (for example, `game_system_arena` can suggest Arena), but an identifier/alias-only match is capped at a weak signal and cannot auto-create a primary assignment. Strong proposals still remain `unreviewed`.

The command reads the package only. It does not change any JSON file, SQLite database, Core v2 schema, bot prompt or runtime behavior. It also audits relations as a companion queue so entity links can be reviewed alongside facts.

## 17. Personality preservation

Knowledge and retrieval changes must preserve the established NOCTURNE character. The protected voice, fictional public legend, private-memory boundary and conversational behavior are specified in `nocturne/docs/PERSONALITY_PRESERVATION.md`.

The audit is a standalone developer utility. It does not import the personality module, runtime or Polina memory components. The canonical personality and Polina privacy files remain unchanged in this branch.


## 18. Strict fact-claim validator prototype

The first executable validator is implemented at `nocturne/core_v2/domain_validator.py`. It is deliberately separate from `expert/runtime.py` and is not yet used to filter live player answers.

### Input contract

Each claim is validated against:
- an exact `fact_id` and `version`;
- one or more requested domain IDs;
- expected subject entity types, when the answer requires a particular type;
- the claimed stat identifier, if the claim names a stat;
- structured numeric assertions with optional units;
- target game version and evaluation date, when supplied.

The validator reads the Core v2 database only. It never writes, repairs, reclassifies or approves a fact, domain link or evidence record.

### Hard requirements

A claim is blocked unless all of these are true:

1. The exact fact version exists.
2. The fact has a reviewed primary or secondary domain assignment matching a requested domain.
3. The subject entity type matches the expected type, when a type is required.
4. At least one supporting or qualifying evidence snapshot is reviewed and explicitly scoped to the requested domain.
5. The evidence excerpt supports the numeric value and unit when the answer includes a number.
6. The evidence domain must match the specific reviewed domain assignment of this fact version. In a multi-domain comparison, evidence from another requested mode cannot validate this fact.
7. The fact is not disputed, outdated, before its `valid_from` date or after its `valid_until` date.
8. If the fact is server-scoped, the target server must be supplied and match. A server-specific observation is never silently generalized to every server.
9. A stat-specific claim must match the fact's structured `stat_id`; a missing stat identifier is not treated as proof of the requested stat.
10. No open conflict or reviewed contradictory evidence exists for that fact version.

A source ID by itself is not sufficient. A reviewed evidence excerpt scoped only as `context_only` is not sufficient. A fact from Arena cannot support a Rite of War answer just because the same Warden appears in both modes.

### Warnings versus blocking violations

Community, archive and observed-API facts may remain usable with explicit attribution; they are not silently promoted to official status. A game-version mismatch is a warning unless the fact is already explicitly expired/outdated. A future planner should preserve those qualifications in natural NOCTURNE speech rather than printing validation codes to the player.

The implementation currently covers these hard failures and warnings: domain required/unknown, missing fact version, unclassified fact, domain mismatch, evidence-domain mismatch, missing reviewed evidence, context-only evidence, entity-type mismatch, stat substitution or missing stat metadata, unsupported number/unit, open conflict, disputed/outdated fact, future or expired validity windows, server-scope mismatch/missing target, and differing game version. Qualifying evidence is retained with a warning so its limitations are not dropped.

### Important limitations

This prototype does not yet prove arbitrary causal claims, detect every dropped condition in free-form prose, or verify formulas. Those require structured predicates/conditions and a claim parser. It also does not interpret patch-note language beyond the version/status/evidence data already stored. Do not treat the validator as a general natural-language fact checker.

### Rollout rule

Before runtime integration:
- add reviewed `fact_domain_links` and `evidence_domain_links` for the pilot domains;
- pass structured fact references from the answer planner into `validate_fact_claims`;
- test one response with multiple independently scoped claims;
- render or regenerate the answer without exposing validator codes;
- compare response quality and personality regression tests;
- only then add a controlled feature flag for strict evidence enforcement.

Until then, the current expert runtime continues unchanged. The validator is a development/test component, not a production behavior change.

## 19. Next implementation step

Do not bulk-tag the 847 facts yet. Run the audit in a disposable workspace, inspect the proposed classifications and manually review high-impact mechanics first. The review queue must be corrected and accepted before a separate importer writes any domain links.

After review, import only approved mappings transactionally, compare fact/source/evidence counts and hashes before and after, then add strict Core v2 retrieval. Until that work is complete, the new domain links must not be used as if the legacy facts were already classified.

This keeps the current working bot stable while turning the knowledge package into a traceable, typed, version-aware game ontology.

## 20. Deterministic human review queue

The module **nocturne.core_v2.domain_review** converts the read-only audit output into a review queue. It does not import, approve, reject, or apply domain assignments.

Build the queue from an existing audit artifact:

    python -m nocturne.core_v2.domain_review build --audit-dir ./artifacts/domain-audit --output-dir ./artifacts/domain-review

The output contains:
- **review_queue.jsonl**: complete machine-readable queue, one fact or relation per line;
- **review_queue.csv**: spreadsheet-friendly view with the same records;
- **review_queue_summary.json**: counts, policy and audit fingerprint;
- **review_decisions.template.json**: empty decision manifest bound to this exact audit snapshot.

Every item preserves the audit candidate scores/reasons, proposed primary and secondary domains, flags, linked source IDs, source status, and the fact/relation fields needed for human inspection. The queue is sorted by review urgency:

| Priority | Meaning | Typical cases |
|---|---|---|
| P0 | Integrity or identity risks | Power/Strength/Dominance collisions; unresolved subject or relation endpoint; broken source ID |
| P1 | Domain-boundary risks | Ambiguous primary domain; strong signals from more than one gameplay system |
| P2 | Clear heuristic proposal | A proposed primary domain that still needs a source-level decision |
| P3 | Weak or missing signal | Weak candidate or unclassified/general mechanic; do not force a domain |

The priority is a triage order, not a confidence score and not an approval. A fact can have a plausible domain and still remain unreviewed.

### Decision manifest

A reviewer fills **review_decisions.template.json**. The manifest must keep the audit snapshot date and SHA-256 fingerprint unchanged. Its decisions array accepts these actions:
- **approve**: accepts the proposed primary domain;
- **change**: selects another valid domain and explains the semantic reason if that domain was not among the heuristic candidates;
- **reject**: rejects the current proposal with a reason;
- **needs_evidence**: records the evidence gap and leaves the assignment unreviewed;
- **defer**: leaves the item for later review.

An approve or change requires at least one evidence item with:
- a source_id already linked to that exact fact/relation;
- a domain_id naming the exact primary or secondary domain supported by this evidence;
- a precise locator such as a URL fragment, page, heading, section, or timestamp;
- an excerpt or a specific quotation/paraphrase note;
- a stance of supports, qualifies, or context_only, with at least one supports or qualifies item for every assigned domain.

Evidence for Arena cannot validate a League assignment on the same record. Every secondary domain needs its own domain-scoped supporting or qualifying evidence. The queue fingerprint covers all review-relevant record fields and is recomputed by the validator, so edits to facts or queue rows invalidate the review manifest.

Qualifies evidence means the reviewer must preserve the evidence's conditions and limitations. Context-only evidence can provide context but cannot justify approval by itself. A bare source ID is not a locator.

Validate a completed manifest:

    python -m nocturne.core_v2.domain_review validate --queue-dir ./artifacts/domain-review --decisions ./artifacts/domain-review/review_decisions.json

The validator rejects stale fingerprints, duplicate or unknown records, invalid/deprecated domains, missing reviewer/timestamp, unlinked sources, missing precise locators, empty excerpts, unsupported evidence stances, unsupported approvals, and unexplained domain changes. It emits a validation report only. There is deliberately no apply command in this module.

### Current snapshot result

For audit snapshot **2026-12-18**, the generated queue contains 961 records (847 facts and 114 relations):
- P0: 22
- P1: 347
- P2: 446
- P3: 146

All 961 records currently have **source_reference_only** evidence state in the general queue: the package contains source IDs, while precise per-domain excerpts are being recorded in the P0/P1 decision manifests. This does not block the legacy Wiki/guide retrieval path or ordinary player-facing answers. It means only that a bulk Core v2 domain-link import must wait for the required review records.

The queue fingerprint binds decisions to the exact audit snapshot. If the underlying facts, candidates, source IDs, or audit snapshot change, the manifest must be regenerated and reviewed again.

### Current review manifests

- `nocturne/data/reviews/2026-12-19_p0_domain_decisions.json`: 22 P0 decisions, currently 8 approve, 2 change, 11 needs_evidence and 1 reject.
- `nocturne/data/reviews/2026-12-19_p1_cross_domain_decisions.json`: 48 cross-domain decisions, including Warden Power, four Attributes, rankings/events, Familiar Boons/Eggs, Lover relationships, Heir/Family effects, Bloodtide/Guild permissions, Masquerade, Rite of War and Underworld.
- CI validates both manifests against the exact queue fingerprint. Validation reports whether a proposed domain link has a source-backed locator; it does not apply the decision.

**Important meaning of “reviewed”:** it means the source excerpt and its domain scope were checked by the project reviewer. It does not mean the developer confirmed the mechanic. A community guide, Fandom page, experienced-player test or Guild-leader guide can be reviewed and can support a practical gameplay fact. Source class remains `community`; it is not demoted to hypothesis merely because it is not developer documentation.

### Safety boundary

This module is independent of expert/runtime and personality/private-memory modules. It does not write package JSON, SQLite, fact_domain_links, evidence_domain_links, live retrieval configuration, or bot personality. A separate transactional importer may be designed only after the human decisions are validated and independently reviewed.

## 21. Internal evidence, natural expert speech

Source provenance is an internal quality-control layer. It is required for validation, conflict resolution, version checks and future correction of a fact. It is not a mandatory part of player-facing wording.

### Normal answer behavior
- Start with the game decision or practical conclusion. Explain the mechanic, trade-off and conditions in ordinary NOCTURNE voice.
- Do not volunteer source names, URLs, filenames, wiki labels, guide counts, evidence IDs or phrases such as “according to the guide”, “I found this on the wiki” or “the source says”.
- Do not add a bibliography to an ordinary build, team, resource or event answer.
- Use source details only when the player explicitly asks where the information came from, requests a link, or asks how the conclusion was verified.
- Never pretend to have personally tested a mechanic or played an account. Expert confidence comes from correct distinctions, practical reasoning and precise conditions, not invented first-person experience.

### Confidence without source narration
The system still distinguishes official/current, community, archived, unreviewed and hypothetical material internally. Translate those distinctions into useful natural language only when they affect the player's decision:
- an old or version-specific mechanic can be described as “in the older version” or “this may differ on the current server”;
- an unverified numerical value should be framed as approximate or provisional, or omitted;
- a conflicting mechanic should be explained through the conditions that change it (mode, server, version, account stage, event state);
- a missing current schedule should be stated as unknown, without pretending that the underlying event mechanic is unknown.

Do not turn every community recommendation into a disclaimer. A practical strategy can be delivered directly when its assumptions are clear. Uncertainty should be visible only where it changes the choice or prevents a reliable exact number.

### Runtime enforcement
nocturne.expert.runtime now applies the following response policy:
- the normal prompt explicitly keeps provenance internal;
- a source-disclosure instruction is enabled only when the latest player message explicitly asks for a source or link;
- routine prefixes such as “по собранным гайдам сообщества” and standalone “вот ссылка” narration are removed from normal natural-language answers while retaining the advice;
- unrequested URLs and Markdown source links are removed from normal natural-language answers;
- explicit source requests preserve source details, where they are actually present in the offered evidence;
- provisional/community numbers receive neutral wording such as “Ориентировочно”, not an automatic attribution to a guide or player community.

This is a presentation-layer change only. It does not lower the internal evidence bar, promote community facts to official status, weaken numeric validation, alter game knowledge, change retrieval ranking, or modify nocturne/personality.py. The character and underlying evidence controls remain intact.

## 22. Separate Strength, Warden Power and Dominance components

Migration 006 separated the four Warden attributes from Warden Power and the aggregate Dominance family. Migration 007 refines Dominance into a parent and two historical components:
- \`warden_attributes\`: only Strength, Allure, Intellect and Spirit;
- \`warden_power\`: the distinct Power / Combat Power metric of an individual Warden;
- \`account_progression\`: parent category for profile-level progression metrics;
- \`account_dominance\`: aggregate/profile Dominance category;
- \`warden_dominance\`: the Warden-related component of Dominance;
- \`intimacy_dominance\`: the Intimacy-related component described in older community material.

The older World of Geek Stuff Resources Guide (published 2024-08-23, updated 2025-04-09) explicitly names Warden Dominance and Intimacy Dominance as two groups. It lists Warden Level, Warden Talents, Books, Aura, Scarlet Bond, Skill Tree and Skins under Warden Dominance; it associates Intimacy Dominance with training and marrying children. The same article is internally inconsistent about what exactly the Profile total sums. Treat this as a historical community taxonomy, not an authoritative current formula or a verified current-client equation.

Generic aliases \`Dominance\` / \`Господство\` now have unresolved resolution status. The audit only proposes:
- \`warden_dominance\` when the fact explicitly says Warden / Individual Warden Dominance;
- \`intimacy_dominance\` when the fact explicitly says Intimacy Dominance;
- \`account_dominance\` when the text explicitly says Profile / Total / Account Dominance;
- generic, context-free Dominance remains a weak signal and cannot auto-select a component.

This removes the previous broad grouping where Power, Dominance and attributes could all be routed to \`warden_attributes\`. The classifier also treats a bare word “Power” as a weak signal; explicit “Warden Power”, “Power potential”, “combat power” or “Боевая мощь” can propose \`warden_power\`. Named base attributes propose \`warden_attributes\`.

This is a taxonomy correction, not a bulk fact migration:
- no existing fact or relation receives a new domain link automatically;
- mixed-stat statements remain in manual review;
- a candidate classification does not confirm the truth, version or current availability of a mechanic;
- evidence for each primary/secondary domain must support that exact component;
- a generic Dominance claim cannot be validated against Warden Dominance or Intimacy Dominance evidence without an explicit scope bridge.

### P0 mechanics review

See \`nocturne/docs/P0_STAT_MECHANICS_REVIEW.md\` for source-by-source findings. The current review has:
- narrowed the Warden attribute role map to the four qualitative attributes, separating general Strength/combat language from mode-specific Power requirements;
- narrowed the Conclave attribute fact to the four Seal branches and corresponding Book bonuses supported by the inspected overview;
- retained the Fandom community-Wiki claims that Conclave Seal upgrades increase Dominance without increasing Warden Power as community mechanics, while keeping their numerical impact separate from the directly documented attribute and Book bonuses;
- corrected the old generic Warden-Dominance fact to the canonical \`metric_warden_dominance\` entity and attached the old third-party source as historical evidence;
- canonicalized Ember/Ash, Nefertiti/Ramses and Warden Power fact subjects where exact entities already exist;
- added a canonical \`metric_intimacy_dominance\` catalogue entity;
- retained the community Power equation as a usable estimate model and added `/calc мощь` with explicit Russian inputs for level, Strength Talent multipliers and Strength Book Bonus;
- left composite encyclopedia chapters and unresolved relation endpoints in manual review.

These package corrections do not create reviewed Core v2 evidence snapshots or approve domain assignments. P0 records remain unreviewed until exact locators/excerpts are attached and a decision manifest passes validation.



### Partial P0 review outcome (2026-12-19)

The current P0 decision manifest is \`nocturne/data/reviews/2026-12-19_p0_domain_decisions.json\`. It is pinned to audit snapshot \`2026-12-18\` and queue fingerprint \`cf65be466de71c7663e195069db2e9c6edd54400c4f4e4d401d40d9ce3974adb\`.

CI validates all 22 P0 decisions with the production review validator: 7 domain-placement approve/change decisions, 14 explicit \`needs_evidence\` decisions, and 1 rejected gameplay-domain classification for an editorial protocol chapter. Result: \`valid=true\`, 0 errors, 14 warnings, \`applied=false\`.

The warnings are intentional: the corresponding records remain unreviewed. Validation does not create fact/relation domain links, modify package truth-status, apply SQLite writes, approve a current Power formula, or change live runtime retrieval. Domain classification, claim truth, source authority and current-version validity remain separate review questions.


## 23. Codex ingestion (2026-12-19)

The six-volume Russian NOCTURNE Codex (47 chapters, edition 1.0, snapshot 2026-12-18) and the dedicated practical guides are registered as local knowledge-package sources. They are curated community references, not developer-origin documentation. The version-history index is registered separately as an official release-note digest and only supports facts explicitly named in the cited version.

The package gained 9 Codex-oriented source records (six-volume Codex, economy, Warden roster, rankings, Fishing, Arena/attack, player slang, official patch index and review/screenshot protocol) and 30 atomic facts. These include resource conversion loops, roster progression models, ranking action semantics, forecast versus live event state, Fishing and Arena tactics, mode boundaries, selected patch-version changes, Familiar/Squad Power distinction, relationship-buff separation and screenshot/fact-passport rules.

Package snapshot after expansion: 148 source rows, 505 entities, 877 facts, 114 relations. All 30 new facts resolve their source IDs; their core entity identities are present. Local Codex files are not enabled for external auto-sync. The new source rows remain in the local repository and are available through the existing knowledge retrieval paths.

This was a package update only. No Core v2 bulk import, runtime migration, production DB, VPS, systemd or Telegram service operation was performed. The live personality and private-memory modules remain untouched.
