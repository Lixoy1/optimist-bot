# P0 review: Attributes, Warden Power and Dominance components

**Review snapshot:** 2026-12-18 knowledge package  
**Prepared:** 2026-12-19  
**State:** research memo; no fact is approved, rewritten or imported by this document  
**Scope:** high-risk P0 records that can cause NOCTURNE to confuse the four Warden attributes, Warden Power, Warden Dominance, Intimacy Dominance, aggregate Account Dominance, Conclave bonuses and mode-specific rules.

## 1. Decision in brief

The data model previously grouped three different concepts in or near \`warden_attributes\`. P0 review shows that Dominance itself also needs an internal hierarchy rather than one flat metric.

The current working taxonomy must keep these concepts separate:

1. **Warden attributes** — Strength, Allure, Intellect and Spirit. They are the four base attribute lines on a Warden.
2. **Warden Power** — a per-Warden combat metric used by particular game mechanics/modes. Do not equate it with the Strength attribute.
3. **Warden Dominance** — a component of Dominance associated with Warden development.
4. **Intimacy Dominance** — a distinct component associated in older community material with Heir training and marriages.
5. **Account / Profile Dominance** — the aggregate/profile-level Dominance category. Do not assume its current total formula from old community material.

Core v2 migration 006 introduced \`warden_power\` and \`account_dominance\`, plus \`account_progression\`. Migration 007 refines \`account_dominance\` into a parent category with \`warden_dominance\` and \`intimacy_dominance\` child domains. Generic aliases “Dominance” and “Господство” are unresolved because they do not identify which layer is meant.

The older World of Geek Stuff Resources Guide (published 2024-08-23, updated 2025-04-09) explicitly names both Warden Dominance and Intimacy Dominance. However, the same page is inconsistent when it describes what the profile total includes: it first says Dominance is the total of attributes and Intimacy score split into two groups, then later describes the profile total as the total of Warden attributes. This source is low-reliability historical community guidance, not a current formula. It supports the existence of two named components, not an exact current aggregation rule.

**No P0 domain decisions have been applied.** The package records have been corrected only where a source claim could safely be narrowed or a canonical entity already existed. Existing Core v2 fact/relation domain links remain absent/unreviewed; this pass does not create reviewed evidence snapshots or alter runtime retrieval.

## 2. What the current evidence does and does not establish

### 2.1 Conclave Seal trees

The current public Conclave overview describes four Seal branches:
- Strength Seal increases Strength for Wardens and at some levels increases Strength obtained from Warfare Books;
- Allure Seal increases Allure and the corresponding Aesthetic Book gain;
- Intellect Seal increases Intellect and the corresponding Alchemy Book gain;
- Spirit Seal increases Spirit and the corresponding Occultism Book gain.

Its “What bonuses does the tree give” section distinguishes direct fixed attribute additions from percentage increases to the relevant Book-derived attribute.

**Source locator for review:** \`gvo_conclave_tree\`, URL \`https://gameofvampires.com/ru/derevo-konklava-obzor/\`, headings “Четыре ветки Печатей” and “Какие бонусы даёт дерево”.  
**Source class:** third-party editorial/game guide; not developer documentation. The site also promotes a separate assistant service, so do not treat it as an official game publisher or an independent second source.

This material supports the attribute/book-bonus statements. It does **not** by itself establish either of these separate claims:
- that a Seal upgrade increases Account Dominance;
- that a Seal upgrade cannot increase Warden Power.

Those statements occur in the old Fandom-based fact cluster, but the registered Fandom page is marked as a community Wiki page that may be a stub/under construction, and its content has not been independently inspected in this review. Keep both metric-effect claims unapproved until a precise, inspectable excerpt or current client observation exists.

### 2.2 Four Warden attributes

The Warden overview describes four attributes and their broad roles:
- Strength — primarily combat effectiveness;
- Allure — Blood collected from the Castle;
- Intellect — Nectar collected from the Castle;
- Spirit — Bats collected from the Castle.

**Source locator for review:** \`gvo_warden_overview_ru\`, URL \`https://gameofvampires.com/ru/smotriteli-obzor/\`, headings “Как устроено развитие Смотрителей” and “Основные характеристики”.  
**Source class:** third-party editorial/game guide, not official developer documentation. It is from the same publisher/network as the Conclave overview and therefore is not independent corroboration.

Use this as a clean four-attribute vocabulary map. Do not convert “Strength improves combat effectiveness” into a precise Power formula or into a guarantee for every mode.

### 2.3 Power versus Dominance in an older community guide

The World of Geek Stuff Warden guide explicitly separates:
- “Total Talent Stars – Dominance Potential”: sum of all talent multipliers;
- “Total Strength Stars – Power Potential”: sum of Strength Talent multipliers only;
- Scarlet Bond: the article says it helps Dominance but does not influence Power;
- Auras: the article describes different aura scopes and says some Dominance bonuses do not influence Power.

**Source locator for review:** \`src_worldofgeek_best_warden_guide\`, URL \`https://www.worldofgeekstuff.com/best-warden-to-level-in-game-of-vampires-guide/\`, dated 2024-08-06 and updated 2025-04-09; headings “Total Talent Stars – Dominance Potential”, “Total Strength Stars – Power Potential”, “Lovers”, and “Auras”.  
**Source class:** third-party community guide; author explicitly presents recommendations as suggestions and playstyle-dependent advice.

This is strong historical evidence that the two metrics were treated differently in that guide's version/context. It is **not** a current authoritative formula. Do not turn old caps, star ranges, multiplier totals or the Scarlet Bond/Aura exclusion into timeless guarantees.

### 2.4 Formula candidate

The fact \`kb_25b92e8d83a7\` contains a candidate Power equation:

\`(Warden Level) × 20 × (Total Strength Talents) + 100 × (Strength Book Bonus)^0.5\`

The package itself links the claim to \`wiki_power\` and an older World of Geek resource guide. The Power Wiki page is marked as a stub/verify item. The candidate does not have a reviewed current-game excerpt or a reproducible current-client test.

**Decision:** keep this formula non-executable and do not use it to calculate Power. Do not repeat its constants as a current rule. A current screenshot or controlled before/after observation should record Warden level, Strength talents, Strength books and the displayed Power value, while changing one variable at a time.

### 2.5 Practical progression advice

The Russian beginner guide recommends choosing a small core group rather than spreading scarce resources across every Warden, and suggests a starting specialist for each of the four attributes. It also says the first group is not permanent: reassess as new Wardens become available.

**Source locator for review:** \`src_gov_beginner_guide\`, URL \`https://gameofvampires.com/ru/nasledie-vampirov-gajd-dlya-novichkov/\`, headings “Не прокачивайте всех Смотрителей одновременно” and “Выберите четырёх основных Смотрителей”.  
**Source class:** third-party strategy guide, not official documentation.

This is safe as stage-qualified strategy, not as a rigid universal team composition. The recommendation should adapt to account stage, available Wardens, modes and resource constraints.

### 2.6 The Reddit Dominance Sprint

The Reddit guide \`src_reddit_15m_dominance_guide\` is a specialised player challenge, not a standard account plan. The recorded 90/10 allocation in \`kb_71a9c2f01136\` is explicitly about spendable Talent EXP, not category-specific Talent Scrolls. The author also reports an unusually large Anniversary Talent EXP reward.

**Decision:** do not present 90/10 as a universal optimisation rule. Keep it as a dated, event-assisted example that applies only when the user's goal and available resources match that challenge.

## 3. P0 fact clusters and required treatment

| Record(s) | Current risk | Required treatment |
|---|---|---|
| \`kb_1461c18c55fd\`, \`kb_377dd9ece4c9\`, \`kb_50047b197f40\`, \`kb_fb7f3cac61aa\` | Four similar Conclave claims combine attribute gains, Dominance gain and “no Power” into one assertion. | Split into atomic claims: attribute mapping; Book bonuses; Dominance effect; Power effect. Only the first two have a precise locator in the inspected Conclave overview. Keep the two metric-effect claims unreviewed pending direct evidence. |
| \`kb_25b92e8d83a7\`, \`kb_6bcd23404c7c\` | Power formula/definition comes from a stub/older guide and lacks current validation. | Keep non-executable; separate definition, candidate inputs and candidate equation. No exact calculation until current evidence is reviewed. |
| \`kb_71a9c2f01152\`, \`kb_b2614cf126a3\` | Old guide claims about Scarlet Bond, Auras, skins and individual Warden Dominance could be mistaken for current universal rules. | Split the effects by source and target metric; retain historical scope; resolve generic \`warden:individual\` subject before assignment. |
| \`kb_7e04657c1d51\`, \`kb_71a9c2f01126\` | Strength's combat/Power role and the four resource attributes are mixed with Explore/Bloodtide/resource domains. | Separate each attribute's effect from mode-specific Power requirements. Do not infer the same Strength-to-Power rule in every mode. |
| \`kb_nocturne_encyclopedia_chapter_03\` | Composite chapter combines Dominance, Power, Prestige and account progression. | Split into atomic metric definitions and sources. Treat the chapter as synthesis, not a single fact. |
| \`kb_nocturne_encyclopedia_chapter_05\`, \`kb_nocturne_encyclopedia_chapter_06\`, \`kb_nocturne_encyclopedia_chapter_08\`, \`kb_nocturne_encyclopedia_chapter_09\` | Composite Wardens/talents/resources/auras/Scarlet Bond strategy. | Split roster selection, attribute specialisation, talent investment, aura scope and Scarlet Bond effects. Keep older caps and numerical ranges historical. |
| \`kb_nocturne_encyclopedia_chapter_19\` | Explore and Masquerade are described together; contains mode-specific costs, Luck and Bats. | Split Explore combat/Power/Strength claims from Masquerade Luck, stamina and spending mechanics. Never route one mode's rules into the other. |
| \`kb_nocturne_encyclopedia_chapter_43\` | One composite recommendation includes Nectar, Bats, Luck automation, Masquerade and Power/Dominance. | Decompose into separate economy, Masquerade and Warden-metric claims. Each recommendation must have its own relevant evidence and conditions. |
| \`kb_nocturne_encyclopedia_chapter_47\` | This is an answer-quality protocol, not a game mechanic. | Move to internal editorial/policy documentation; do not retrieve it as game evidence. |
| \`kb_71a9c2f01138\`, \`kb_71a9c2f01136\`, \`kb_71a9c2f01137\` | Single-player Dominance Sprint observations could become general progression rules. | Keep as a historical challenge case. Preserve the Talent EXP vs fixed-scroll distinction; never recommend the ratio without matching event and account assumptions. |
| \`kb_975ab547bdca\`, \`kb_d4a04994f3ef\`, \`kb_0f12df4cff02\`, \`kb_fa5f5de6d799\` | Ember/Ash and Nefertiti/Ramses entity resolution is incomplete or inconsistent. | Resolve the canonical entity/type from catalogue/source evidence before any domain approval. Do not infer type from an alias string. |
| \`kb_b2614cf126a3\` | Subject \`warden:individual\` is generic, not a resolved Warden entity. | Replace with an explicitly generic subject/entity type only if the schema supports it; otherwise split into a general rule with its full scope and evidence. |
| \`rel_255c6a7d037c\`, \`rel_6fe979b0b8e9\`, \`rel_a555efcdf873\`, \`rel_d6349692b82e\`, \`rel_eba216633fc2\`, \`rel_f1766d06b0f0\`, \`rel_82c6f8cc40ca\`, \`rel_84cb310b8a02\` | One or both relation endpoints are unresolved. | Resolve exact source entities and endpoints first. Do not manufacture endpoint IDs from the relation wording. Keep the relation unreviewed until resolved. |

## 4. Safe expert-answer policy

For ordinary player answers, NOCTURNE should speak directly and naturally. Source provenance remains internal unless the player asks for it.

The following reasoning boundaries must remain active:
- Strength is not Power.
- Power is not Dominance.
- Dominance is not a guaranteed proxy for combat performance in every mode.
- A bonus to an attribute does not automatically prove a bonus to Power.
- A bonus to Dominance does not automatically prove a bonus to Power.
- A mode-specific stat rule must be scoped to that mode.
- A candidate formula is not executable merely because the package contains numbers.
- If an old guide and a current in-game observation disagree, prefer the current observation for that exact server/version and preserve the disagreement for review.

Example of a normal player-facing conclusion (not a citation template):
> «Для Войны гильдий смотри на Dominance составов, а для режима, где проверяется Power Смотрителя, оценивай именно Power. Высокое общее Господство ещё не гарантирует нужную боевую мощь.»

The wording should adapt to the actual question and the confirmed mode. Do not repeat these definitions mechanically in every reply.

## 5. Review state and follow-up evidence work

- Migration 006 adds taxonomy only; it does not create \`fact_domain_links\` or \`evidence_domain_links\` for any existing package record.
- The four Conclave records and all other P0 records remain \`unreviewed\`.
- The current audit package has source IDs but lacks exact section locators/excerpts for those fact rows. The locator names in this memo are research notes, not an imported evidence snapshot.
- Before a decision manifest can approve a claim, attach an exact source locator and excerpt to the relevant source ID and exact domain. Each primary/secondary domain needs its own supporting or qualifying evidence.
- The next controlled validation should compare displayed Warden Power and Account Dominance before/after one Conclave Seal upgrade and one Scarlet Bond/Aura change, while holding the Warden's level, talents, books, server and game version constant. Record screenshots and the exact client screen/field labels. Do not infer causation from a multi-variable account change.

No live runtime retrieval, legacy package fact, SQLite database, VPS service or bot personality is modified by this memo.


## 6. Dominance decomposition and completed P0 corrections

### 6.1 Source review: two named components, aggregate formula unresolved

**Source:** \`src_worldofgeek_resources_guide\`  
**URL:** \`https://www.worldofgeekstuff.com/game-of-vampires-resources-guide/\`  
**Publication/update:** 2024-08-23; updated 2025-04-09  
**Exact section locators:**
- \`Dominance → You Get Warden Dominance From\`
- \`Dominance → You get Intamcy Dominance from\` (the page misspells “Intimacy” in this heading)
- \`Dominance → What Dominance is\`
- \`Dominance → Total Dominance is shown on your profile\`

The Warden component list in that guide is: Warden Level, Warden Talents, Books, Aura, Scarlet Bond, Skill Tree, Skins. The Intimacy component list is: Training Children and Marrying Children.

The same page states that Dominance is a total of attributes and an intimacy score split into those two groups, but later describes Profile Total Dominance as the total of all Warden attributes. These descriptions do not form a consistent enough basis for a precise aggregation equation. The safe treatment is:
- recognise the two component names as historical community terminology;
- keep the aggregate/profile layer distinct;
- do not assert that every current profile total is exactly the sum of those two components until checked in the live client;
- do not reuse component-level sources as if they were the exact aggregate formula.

The guide also lists Dominance uses in Castle resource generation, Explore bat efficiency, Rite of War, Nightwings Race and Arena. Because it is a 2024–2025 community guide and those uses can be mode/version-dependent, keep them historical rather than universal runtime rules.

### 6.2 Current package edits in this P0 pass

The following content corrections are in the feature branch. They do not create Core v2 domain links or approved evidence snapshots.

| Record | Change | Why |
|---|---|---|
| \`kb_b2614cf126a3\` | Subject changed from generic \`warden:individual\` to canonical \`metric_warden_dominance\`; claim rewritten as a historical list of Warden Dominance inputs; source narrowed to \`src_worldofgeek_resources_guide\`. | The prior subject was unresolved and the claim lacked a source locator that could distinguish this component from total Account Dominance. |
| \`kb_71a9c2f01126\` | Attribute map narrowed to the four qualitative roles; Strength says “primarily associated with combat effectiveness” and no longer claims a direct all-mode Power/Bloodtide rule. | The Fandom Attributes page is a Stub; the public Warden overview supports the four attribute roles but not one universal Power formula. |
| \`kb_7e04657c1d51\` | Rewritten to the qualitative Strength/combat relationship, with mode-specific Power requirements explicitly separated. | Removes the Fandom-stub-derived implication that the same Strength-to-Power rule applies to every mode. |
| \`kb_377dd9ece4c9\` | Conclave fact narrowed to the four Seal branches and matching Book bonuses; source list reduced to \`gvo_conclave_tree\`. | The inspected Conclave overview supports these specific statements only. |
| \`kb_50047b197f40\` | Conclave fact narrowed to the same attribute/Book effects and no longer says “Dominance, not Power”. | Removes unsupported metric effects from an otherwise valid Conclave attribute fact. Kept under its legacy ID pending duplicate consolidation. |
| \`kb_1461c18c55fd\`, \`kb_fb7f3cac61aa\` | Status changed to \`disputed\`; explicit note says the Fandom Conclave Stub is insufficient to establish the Dominance/Power effect. | The source inspected for Conclave does not claim either effect. The claims remain visible for follow-up, not silently deleted. |
| \`kb_6bcd23404c7c\` | Added \`src_worldofgeek_resources_guide\` as a historical companion source; kept formula details outside the current rule. | The old resource guide explains the Warden Power inputs at a broad level, while the Fandom Power page remains a Stub. |
| \`kb_25b92e8d83a7\` | Formula note clarified as a third-party community candidate; still non-executable. | The article reproduces an attributed equation but this is not an authoritative or current formula. |
| \`kb_71a9c2f01152\` | Subject now points to canonical \`metric_power\`. | Power is a metric entity, not a generic game system. The claim remains historical community guidance. |
| \`kb_975ab547bdca\`, \`kb_fa5f5de6d799\` | Subject entity resolved to \`lover_ember\`. | The existing catalogue entity has alternate name Ash; this is a direct identity match. |
| \`kb_d4a04994f3ef\`, \`kb_0f12df4cff02\` | Subject entity resolved to \`lover_nefertiti\`. | The existing catalogue entity has alternate name Ramses and links to Cleo. |
| \`rel_f1766d06b0f0\`, \`rel_6fe979b0b8e9\`, \`rel_a555efcdf873\` | Conclave-Seal source endpoint resolved to \`feature_conclave_seals\`. | The canonical feature entity already exists. Target effects remain unreviewed because Dominance component scope is not proven. |
| \`rel_255c6a7d037c\` | Target endpoint resolved to \`game_system_guild\`. | Exact Guild system entity exists; the membership relation itself still needs source-level review. |
| \`rel_82c6f8cc40ca\` | Target endpoint resolved to \`game_system_attributes\`. | Exact aggregate Attributes entity exists; the Scarlet Bond source endpoint remains unresolved. |

A canonical catalogue entity \`metric_intimacy_dominance\` was added with source status \`community\` and detail status \`historical_component\`. This is a label/entity-resolution aid, not a new official gameplay fact.

### 6.3 Domain approval remains a separate decision

The package fact edits above are content and entity-resolution corrections. They do not mean the following P0 domain classifications are approved:
- Power facts still need exact source/domain locators and must remain non-executable.
- Warden Dominance and Intimacy Dominance are separate components; generic Dominance is unresolved.
- Conclave Seal attribute/Book facts can be reviewed for \`conclave\` primary and \`warden_attributes\` secondary, but claims about Dominance/Power effects remain disputed.
- Reddit sprint facts remain historical community observations. The 90/10 Talent EXP recommendation is specific to the author's event-assisted run, not universal progression advice.
- composite editorial chapters remain navigation/synthesis records, not primary source evidence.
- unresolved endpoints such as Title Shield, Familiar Boons and Alexei remain unassigned until their exact entities and source excerpts are identified.

No decision manifest has been applied. There is still no production migration, runtime domain gating, or bot-personality change.


### 6.4 Partial P0 decisions validated in CI

Decision manifest: \`nocturne/data/reviews/2026-12-19_p0_domain_decisions.json\`  
Audit snapshot: \`2026-12-18\`  
Queue fingerprint: \`f790748b72d7e86d43f39185110125f53d7bbd987ff64a5e3f4aa178ce39011a\`

The manifest covers all 22 P0 queue items:
- 7 approve/change decisions for domain placement, each with a linked source ID, exact section locator and domain-scoped excerpt;
- 14 \`needs_evidence\` decisions, explicitly leaving records unreviewed;
- 1 reject decision for an editorial protocol chapter that is not a gameplay mechanic.

CI ran the real \`nocturne.core_v2.domain_review validate\` command against the exact generated queue:
- \`valid=true\`;
- \`checked_decisions=22\`;
- \`error_count=0\`;
- \`warning_count=14\`, one warning for each deliberate \`needs_evidence\` decision;
- \`applied=false\`.

Important boundary: this approves/rejects only the proposed domain-classification metadata in a review manifest. It does **not** rewrite fact content, change the existing \`community\` / \`disputed\` truth status, create SQLite domain links, approve a Power equation, or alter live runtime retrieval. The 14 unresolved records remain explicitly unreviewed.


## 7. How to interpret P0 review labels in NOCTURNE's answers

The P0 manifest is an ontology/provenance work queue, not a verdict that the underlying community mechanics are false or unusable.

- \`needs_evidence\` means the exact source-to-atomic-claim locator or entity resolution is incomplete for a safe Core v2 domain link. It does **not** mean the encyclopedia must be ignored.
- \`unreviewed\` means the new domain mapping has not been manually committed. It does not erase the original guide, player observation or practical recommendation.
- A strong community guide can still support a working strategic answer. NOCTURNE should speak like an experienced player and use the best available community knowledge; do not make developer confirmation a prerequisite.
- Where a chapter mixes several systems, keep its strategic synthesis available while separating the underlying claims when building structured facts.
- Add a natural caveat only when an actual historical/version condition, disagreement or uncertain numeric value changes the player's decision. Do not blanket every community-based explanation with “not officially confirmed”.
- Preserve the original truth/evidence status internally. Confident player-facing language must not turn a community guide into an official developer statement.

The purpose of P0 is to stop metric substitution and broken provenance, not to make NOCTURNE afraid of using its own encyclopedia.
