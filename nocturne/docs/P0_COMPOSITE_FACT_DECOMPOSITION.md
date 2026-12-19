# P0 composite fact decomposition plan

**Snapshot:** 2026-12-18 knowledge package  
**Prepared:** 2026-12-19  
**Status:** proposal only; this document creates no new package facts or Core v2 links.

## Why this document exists

Several high-priority records are entire editorial encyclopedia chapters stored as single facts. They combine mechanics from unrelated game systems, multiple source authorities, and recommendations with different assumptions. A single primary domain cannot safely describe them.

Their component claims should be extracted into atomic facts, each with:
- one subject and one predicate;
- one narrowly scoped value;
- explicit mode/stat/version/account-stage scope where relevant;
- original source_id values, not the encyclopedia chapter as its only source;
- a precise locator (URL + heading/subheading/paragraph, or client screenshot + screen/field);
- a separate truth status (official/community/historical/hypothesis/disputed);
- domain assignments scoped separately from whether the underlying claim is true.

The encyclopedia is useful as a navigational synthesis. It is not evidence for itself.

## Source-reference integrity issue

The encyclopedia chapters use shorthand markers such as [S01], [S02], [S03], [S08] and [S09]. The chapter files say these markers correspond to a source catalogue, but the inspected package does not provide a complete stable Sxx-to-source_id crosswalk next to the fact records. Separate research notes list many underlying URLs, but the one-to-one mapping for all Sxx labels must be recovered and checked before any claim relying only on an Sxx marker is approved.

Until that crosswalk exists:
- do not convert [S03] into a guessed source ID;
- do not treat a chapter-level source_id=src_nocturne_encyclopedia_2026_12_18 as the original article;
- do not cite a source for an atomic claim unless the exact relationship between its marker and the source registry is confirmed;
- use independently inspectable source locators where available.

Useful navigation documents already in the repository:
- ru_21_resource_economy_prestige_power.md — resource economy, Prestige, Power and Dominance. This is a community synthesis; its listed original URLs are the evidence sources.
- ru_22_warden_potential_caps_and_multi_mode_roster.md — Warden potential, talents, roster, Auras and old caps. Community synthesis.
- ru_18_warden_profiles_and_talent_catalog.md — Warden profiles and talent catalogue.
- ru_15_daily_activities_masquerade_exploration_and_minigames.md — Exploration, Masquerade and minigames.
- ru_05_conclave_arena_talents_books.md — Conclave, Arena, talents and Books.
- ru_19_dominance_sprint_strategy_special_case.md — one-player Reddit challenge; keep its narrow challenge context.
- ru_00_methodology_and_trust.md — trust and source-handling policy.

## Chapter-by-chapter decomposition

### kb_nocturne_encyclopedia_chapter_03
**Current composite:** Dominance, Power, Prestige and account progression.

Split into at least these claims:

| Proposed atomic claim | Primary domain | Secondary/context domain | Source treatment |
|---|---|---|---|
| Account/Profile Dominance is an aggregate progression metric, not Warden Power. | account_dominance | account_progression | Historical WOG resource guide defines Dominance and its components; its total-profile wording is inconsistent. Keep aggregate formula unconfirmed. |
| Warden Dominance is a separate component associated with Warden development. | warden_dominance | account_dominance | WOG resource guide, section Dominance → You Get Warden Dominance From; community/historical. |
| Intimacy Dominance is a separate component associated with Heir training and marriages. | intimacy_dominance | account_dominance, heirs | WOG resource guide, section Dominance → You get Intamcy Dominance from; the page misspells Intimacy in this heading. Community/historical. |
| Warden Power is a per-Warden combat metric. | warden_power | warden_system | WOG resource guide, section Power; third-party community source. |
| Power is used in named modes such as Fishing, Dark Chasm, Bloodtide and Explore (as described in the source version). | warden_power | fishing, bloodtide, exploration | WOG resource guide, section Power → What Power Does; version-scoped, not a timeless mode list. |
| Prestige is Lord Protector experience and is distinct from Dominance and Power. | account_progression | resources_economy | WOG resource guide, section Prestige; third-party historical source. |
| Sources and sinks for Prestige. | account_progression | relevant modes/events | One atomic source relation per activity; do not aggregate all sources into one unqualified fact. |

Do not keep one statement that says Dominance, Power and Prestige are interchangeable or a single account progression metric.

### kb_nocturne_encyclopedia_chapter_05
**Current composite:** Warden identity, profile, levels, talents, books, equipment and Bond.

Split into:
1. Warden is a character/entity used in battles and game modes — warden_roster.
2. Each Warden has four attributes — warden_attributes.
3. Warden Level and promotion affect progression — warden_roster / warden_progression (new domain only after taxonomy review).
4. Talent profile and per-attribute talent multipliers — warden_talents.
5. Books affect corresponding attributes — warden_attributes; use resources_economy only for cost/source claims.
6. Equipment requirements and rank caps — separate item/rank claims, with version date.
7. Skins and Auras affect either an individual Warden, a group or the account — split by target and effect.
8. Scarlet Bond affects a named component; do not automatically call it a Power bonus — lover_relationships plus warden_dominance only when the exact Warden Dominance effect is what the source says.
9. Choosing a main Warden is a strategy recommendation, not a universal mechanic — warden_roster, marked community and scoped by account stage.

The public Warden overview supports the four base attributes and their qualitative resource/combat roles. The old WOG Best Wardens guide is historical guidance for talent stars, caps and recommendations; it does not become an official rule.

### kb_nocturne_encyclopedia_chapter_06
**Current composite:** Warden selection strategy across early, mid and late account stages.

Split into:
- early-stage resource concentration recommendation;
- mid-stage reassessment/replacement recommendation;
- late-stage roster breadth recommendation;
- four-specialist strategy (one main Warden per attribute);
- single-main-Warden strategy for a narrow Power challenge;
- roster-size requirements by named mode (Rite of War, Catacombs, etc.).

Each is a separate recommendation with a clear stage and mode assumption. Do not mix the four-main-Wardens beginner guide with the Reddit one-main-Warden sprint challenge. They are different strategies for different goals.

Potential domains: warden_roster, warden_talents, warden_attributes, and mode-specific domains only when the advice directly concerns that mode.

### kb_nocturne_encyclopedia_chapter_08
**Current composite:** Talents, Talent EXP, Scripts, Scrolls, Books, equipment and Arena Skills.

Split into:
1. What Talent EXP does — warden_talents.
2. What probability-based Script does — warden_talents, but keep chance claims historical/unverified unless a current tooltip or source is available.
3. What direct Talent Scroll does — separate item/mechanic claim.
4. What Talent EXP Scroll values are — one item/value per item; exact current tooltip required.
5. What Attribute Books do — warden_attributes.
6. What equipment is required to promote Wardens — item progression; exact rank and quantity claims version-bound.
7. Arena Skills are a separate Arena subsystem — arena, not warden_talents.

Do not compress all talent-related consumables into a single scroll type. Script, direct Talent Scroll, Talent EXP Scroll and Attribute Book have different effects.

Conflict to retain: older source sets disagree on probability values for certain Script ranks. For 4★, one Wiki page does not provide a chance while a player calculator derives a value. Keep unknown until exact current in-game evidence is available.

### kb_nocturne_encyclopedia_chapter_09
**Current composite:** Auras, inspiration groups, coins/badges and Scarlet Bond.

Split into:
1. Aura is a bonus system with a defined target scope (individual/group/all Wardens) — warden_talents or a future dedicated Aura domain.
2. Each Aura group and membership — one fact per group and member.
3. Each group bonus — one fact per bonus type and target scope.
4. Aura-upgrade currency and upgrade costs — item/economy facts, separately versioned.
5. Scarlet Bond relation between a Warden and a linked Lover — lover_relationships.
6. Scarlet Bond effect on Warden Dominance — warden_dominance, if supported.
7. Scarlet Bond effect on Warden Power — current evidence says the older WOG guide excludes it; keep historical/qualified and do not infer a current universal rule.
8. Aura effect on Power — separate claim; never infer from its Dominance or attribute effect.

Conflict to retain: the Russian beginner guide and Fandom materials may use different group-bonus values or currencies for Inspiration/Aura. Do not sum values or label them equivalent without matching the exact UI bonus and currency.

### kb_nocturne_encyclopedia_chapter_19
**Current composite:** Exploration, story, Masquerade and follower recruitment.

Split into separate domains:
- Explore chapter/campaign structure, boss checks and Bat costs — exploration;
- Warden Power requirement for an Explore boss — warden_power secondary to exploration, with an exact client/version condition;
- Strength's qualitative relation to Explore progression — warden_attributes secondary to exploration;
- Masquerade movement, Stamina and Luck — masquerade;
- Nectar expenditure for Luck recovery — resources_economy secondary to masquerade;
- follower recruitment/lover recruitment narrative — only if the relevant mechanic is documented; story/lore claims should not be confused with Masquerade system rules.

Never assign the whole chapter to exploration or masquerade alone.

### kb_nocturne_encyclopedia_chapter_43
**Current composite:** practical troubleshooting across unrelated systems.

Split one fact per scenario and per mechanic:

| Scenario | Atomic subjects | Domain assignment |
|---|---|---|
| Spirit is high but Bats are insufficient | Spirit, Intellect, Nectar, Bat supply and sinks | warden_attributes + resources_economy |
| Dominance is high but Fishing is weak | Profile Dominance versus Warden Power requirement | fishing + warden_power; account_dominance only as comparison context |
| Four Wardens are strong but Rite of War is still lost | active roster, guild roles, routes, map-object availability | rite_of_war + warden_roster / guild_management |
| Too many Books invested in one hero | Books, Warden specialization, alternative cost | warden_attributes + resources_economy |
| Player wants to spend every reserve before an event | event scoring, reserve cost, milestone and schedule | events + resources_economy; active-event rules need current schedule |
| Guild members dispute rewards | roles, permissions, distribution policy | guild_management; treat as proposed governance practice, not a game rule unless the client supports it |
| Sinistria schedule remembered incorrectly | event duration, version, current calendar | sinistria + events; use official version history and current Calendar |

The troubleshooting recommendation itself can remain a synthesis, but each underlying mechanic needs its own evidence item and domain assignment.

### kb_nocturne_encyclopedia_chapter_47
**Current decision:** reject as a gameplay-domain item.

This chapter describes NOCTURNE's answer protocol, unknown/uncertain wording, source conflict handling and tone. Those rules belong in internal editorial/prompt documentation, not the game-fact database. The text may remain as a preserved policy document, but it should not be retrieved as a gameplay mechanic or used to train answers to game questions.

## Evidence/source crosswalk required before extraction

For each encyclopedia [Sxx] citation:
1. Recover the exact source title, URL, source type and publication/update date.
2. Match it to a canonical source_id in nocturne/data/knowledge_base/sources.json.
3. Check that the exact source page or client observation supports the atomic claim.
4. Replace the chapter-level citation with the original source_id and precise page/heading/paragraph locator.
5. Preserve community, historical, hypothesis and disputed status; do not promote because the claim is repeated in a synthesis.

Useful independent locators already verified for this P0 pass:
- Warden Overview: https://gameofvampires.com/en/wardens-overview/, heading Main Attributes and subheadings Strength/Allure/Intellect/Spirit.
- Conclave Tree Overview: https://gameofvampires.com/en/conclave-tree-overview/, headings The four Seal branches and What bonuses the tree provides.
- World of Geek Resources Guide: https://www.worldofgeekstuff.com/game-of-vampires-resources-guide/, headings Power, You Get Power From, The Exact math for the math folks, Dominance, You Get Warden Dominance From, You get Intamcy Dominance from.
- Reddit sprint guide: https://www.reddit.com/r/SwagBucks/comments/1lvwsrc/the_game_of_vampires_comprehensive_guide_12515/, headings Wardens, Talents tab, Explore.

These locators establish what the cited source says, not whether the old statement remains true in the current client. Current-version truth may still require an in-game screenshot, controlled before/after comparison or current official patch note.

## Status

- No new fact has been inserted from a composite chapter by this plan.
- Existing composite records remain needs_evidence / unreviewed as recorded in the P0 decision manifest.
- Chapter 47's gameplay-domain proposal is rejected, but its editorial policy content is preserved in documentation.
- The next safe extraction batch should be chapter 03 first (metrics), then chapters 05/06/08/09 (Warden system), then chapter 19 and chapter 43 (mode-separated troubleshooting).


## Important runtime interpretation

The status \`needs_evidence\` in the P0 manifest is a requirement for precise atomization, entity resolution and evidence locators before writing Core v2 domain links. It is not a user-facing confidence rating and does not invalidate the editorial synthesis.

NOCTURNE may use the encyclopedia as practical strategic knowledge while this decomposition is in progress. A detailed player guide can support a working explanation or recommendation without developer confirmation. The bot should qualify only the particular old/conflicting detail that affects the decision, not attach a blanket warning to every paragraph.

Do not turn this review queue into a retrieval blocklist. Its job is to make the knowledge more precise, not to stop the expert from using it.
