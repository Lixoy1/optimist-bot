# P0 review: Attributes, Warden Power and Account Dominance

**Review snapshot:** 2026-12-18 knowledge package  
**Prepared:** 2026-12-19  
**State:** research memo; no fact is approved, rewritten or imported by this document  
**Scope:** high-risk P0 records that can cause NOCTURNE to confuse attributes, Warden Power, Account Dominance, Conclave bonuses and mode-specific rules.

## 1. Decision in brief

The data model previously grouped three different concepts in or near \`warden_attributes\`. That is too broad for reliable retrieval and claim validation.

They must be represented separately:

1. **Warden attributes** — Strength, Allure, Intellect and Spirit. They are the four base attribute lines on a Warden.
2. **Warden Power** — a separate Warden-level metric used by particular game mechanics/modes. Do not equate it with the Strength attribute.
3. **Account Dominance** — a separate aggregate profile/Lord progression metric. It is not a substitute for the Warden Power value required by a specific mode.

Core v2 migration 006 introduces separate taxonomy nodes for \`warden_power\` and \`account_dominance\`, plus \`account_progression\` as their parent category. It narrows the description of \`warden_attributes\` to the four base attributes. **Migration 006 does not assign any of the 847 existing facts.**

All pre-existing P0 facts remain \`unreviewed\`. The point of this pass is to stop the retrieval layer from treating near-synonyms as proof of the same mechanic.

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
