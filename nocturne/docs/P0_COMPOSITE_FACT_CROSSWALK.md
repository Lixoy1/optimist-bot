# P0 encyclopedia-to-atomic-fact crosswalk

**Knowledge snapshot:** 2026-12-18  
**Prepared:** 2026-12-19  
**Purpose:** connect editorial encyclopedia chapters to existing atomic records without duplicating them.

## Core rule

The encyclopedia remains a valid practical synthesis for NOCTURNE's player-facing answers. This crosswalk is not a retrieval blocklist and does not demote community knowledge.

When a chapter summarizes a mechanic, the bot can use the chapter for the strategic picture and the atomic facts below for precise values, mode scope and source history. The chapter-level record is not a replacement for the underlying facts, and the underlying facts do not make the useful synthesis redundant.

No facts are inserted by this crosswalk. It is an index over existing fact IDs. Existing records keep their own truth status, source IDs, comments and version notes.

## Chapter 03 — Господство, Боевая мощь, Престиж и прогресс профиля

**Composite record:** kb_nocturne_encyclopedia_chapter_03

| Mechanic | Existing atomic facts | How NOCTURNE should combine them |
|---|---|---|
| Господство профиля | kb_ffa48fbb7737, kb_1dfa207db4e8, kb_bf2e08ea1846, kb_ac886d03d06b, kb_c9a63b318a8b, kb_a9c15f265193 | Use the general definition, growth sources and practical effects. Some records repeat the same idea from different Wiki pages; keep source provenance separate rather than counting duplicates as independent corroboration. |
| Господство Смотрителя | kb_08be0c9fbaf6, kb_b2614cf126a3 | Treat as a Warden-related component. kb_b2614cf126a3 is the historical WOG component list; it gives no coefficients or complete current formula. |
| Вклад семейной системы / Близости | kb_71a9c2f01111 | Keep separate from Господства Смотрителя and from the Partner's current Intimacy stat. The older WOG guide describes a family/Intimacy contribution but does not establish a reliable current aggregate formula. |
| Боевая мощь Смотрителя: определение и источники | kb_6bcd23404c7c, kb_71a9c2f01152 | Explain Power as an individual combat metric and its historical input list. The Scarlet Bond exclusion is a dated community statement, not an eternal rule for every later build. |
| Кандидат формулы Боевой мощи | kb_25b92e8d83a7, kb_56c8ea30d73e | These are overlapping candidate-formula records. Use the equation as a practical community estimate when the matching inputs are available; do not claim it is a developer formula or silently substitute other Strength values. An automated calculator is a separate implementation task. |
| Использование Боевой мощи в режимах | kb_7938599816e8, kb_cc4a87d14882, kb_dfb6eb3204c1, kb_71a9c2f01151 | Distinguish individual Warden Power checks from profile-total Power, which the older Wiki associates with Ghost Hunting. |
| Престиж | kb_39a3d78ed5be, kb_c6aaeec2b647, kb_21d6acbee4f9, kb_fb770514f714, kb_37fea0319f80, kb_8a796af1cc99, kb_71a9c2f01150 | Use the Lord Protector EXP definition, listed acquisition sources, Prestige Box value and counter-reset explanation. Keep source ages/conditions where they matter. |

**No new fact is needed for the chapter's core distinction.** The current gap is not absence of information; it is a need to retain separate metric identities and not merge profile Dominance, Warden Dominance, Intimacy contribution, Warden Power and Prestige into a single score.

## Chapter 05 — Смотрители: устройство и развитие

**Composite record:** kb_nocturne_encyclopedia_chapter_05

| Subtopic | Existing atomic facts | Usage |
|---|---|---|
| Four attributes and roles | kb_71a9c2f01126, kb_7e04657c1d51, kb_514a35c77f1f, kb_717373061c40, kb_30946b284556, kb_e43868a08779, kb_3ad06ed9af17 | Four main attributes are Strength, Allure, Intellect and Spirit. Their resource roles and combat relationship are separate facts. |
| Talent-star comparison | kb_71a9c2f01160 | Use attribute-specific Talent-star sums rather than Warden rarity alone. Historical ranges in this fact are not hard current limits. |
| Historical development caps | kb_71a9c2f01161 | Keep as an older snapshot; do not silently present old cap values as current. |
| Aura scope | kb_71a9c2f01162, kb_e977b8ee34e7, kb_8b00b11f3160, kb_b7d9711f8256, kb_81a9fc618160 | Distinguish universal, set-specific and self-only effects; distinguish Warden Auras from Partner Presences. |
| Promotion items and equipment tiers | kb_3f31030430de, kb_016910402f02, kb_a252a5095ef1, kb_8fb0f109fd5a, kb_f749cd5fdb18, kb_37ae3ed18467 | One fact for recipe, one for conversion ratios and one for level checkpoints. These are historical Wiki tables and can change. |
| Scarlet Bond and attribute bonuses | kb_3a3db0cd2e85, kb_f1f4c63642d5, kb_717373061c40, kb_b2614cf126a3 | Use the Bond relation and attribute-bonus facts; don't infer that every attribute or Bond bonus changes Warden Power. |

Practical advice already exists in kb_gd_warden_focus, kb_gd_warden_selection, kb_gd_warden_reselect and kb_gd_inspiration_parallel. The chapter can remain the broad explanation; structured facts supply specific character/build comparisons.

## Chapter 06 — Выбор основного состава Смотрителей

**Composite record:** kb_nocturne_encyclopedia_chapter_06

Existing facts:
- kb_gd_warden_focus — early/midgame recommendation for up to four priority Wardens, one per attribute.
- kb_gd_warden_selection — compare the Talent stars for the exact target attribute.
- kb_gd_warden_reselect — when to replace an already-developed main Warden.
- kb_71a9c2f01120, kb_71a9c2f01121, kb_71a9c2f01122, kb_71a9c2f01123, kb_71a9c2f01124 — candidate profiles by attribute and universal late-game candidates.
- kb_71a9c2f01125, kb_gd_inspiration_parallel — maintain a functional core roster while collecting other Wardens for Inspiration bonuses.
- kb_71a9c2f01163 — historical roster-size suggestions for Catacombs, Rite of War and Dark Chasm Titan.
- kb_71a9c2f01164 — explicit disagreement between an older WOG guide and newer beginner guidance about 2-star Wardens.

**Important distinction:** the four-specialist beginner/midgame plan and the Reddit one-main-Warden Dominance sprint are not contradictory universal rules. They solve different account goals and belong to different contexts. Use kb_71a9c2f01135 for the one-main-Warden sprint variant only when the player targets that challenge.

## Chapter 08 — Таланты, свитки, книги и экипировка

**Composite record:** kb_nocturne_encyclopedia_chapter_08

Existing atomic facts:
- kb_71a9c2f01160 — Talent-star multipliers and attribute-specialized evaluation.
- kb_03c3888e7949, kb_a2d1f01d0e4d — Script success chances by star level; 4-star remains unknown.
- kb_be57f9546f31 — direct Talent Scroll upgrades a matching-star Talent.
- kb_04eb4c5003cd — EXP Scroll values.
- kb_00f7e3185b11 — Talent EXP itself is not a probabilistic Script attempt.
- kb_gd_scripts_probabilistic — practical separation between probability-based Scripts and guaranteed/direct scroll use.
- kb_6a1dfc12f938, kb_34d5d612eb25, kb_1896d9e33976 — targeted and random Attribute Book denominations.
- kb_gd_book_priority, kb_gd_book_denominations — player strategy and book-value notes.
- kb_3f31030430de, kb_016910402f02, kb_a252a5095ef1 — Warden promotion equipment.
- kb_0d27857c29d0 — Arena Skills are improved separately in the Gym.

**Keep four item types distinct:** chance-based Script, direct Talent Scroll, Talent EXP Scroll and Attribute Book. A generic answer about “scrolls” is not precise enough to support a spending recommendation.

## Chapter 09 — Ауры, Вдохновение и Кровные узы

**Composite record:** kb_nocturne_encyclopedia_chapter_09

Existing atomic facts:
- kb_71a9c2f01162 — broad Aura scope taxonomy.
- kb_e977b8ee34e7, kb_8b00b11f3160, kb_b7d9711f8256, kb_c5c036b618c0 — Wild Hunt membership and bonus records.
- kb_gd_wild_hunt_inspiration, kb_gd_noir_monsters_inspiration, kb_71a9c2f01132 — Inspiration-group strategy and a recorded Wild Hunt bonus conflict.
- kb_81a9fc618160, kb_f6929c6cf789, kb_1314754b722f, kb_c4a2eab1a880 — Warden Aura versus Partner Presence distinction.
- kb_717373061c40, kb_30946b284556, kb_e43868a08779, kb_3ad06ed9af17 — attribute sources, including relevant books, Bonds, Boons, Conclave Seals and some Auras.
- kb_6bf5415220a5, kb_7d43d2a6eb36, kb_3a3db0cd2e85, kb_7741291e1444, kb_894e39c0768a, kb_f1f4c63642d5 — Partner Intimacy/Attraction/Affinity and Bond effects.
- kb_b2614cf126a3 — historical Warden Dominance input list.

**Existing conflict:** Russian and English community material describes some Inspiration/Aura bonuses with different currency ceilings or scope. Preserve the separate records and explain which bonus, currency and group are being discussed. Do not combine 20% and 30% values as though they are one level.

## Chapter 19 — Исследование, сюжет и Маскарад

**Composite record:** kb_nocturne_encyclopedia_chapter_19

### Exploration / Исследование
- kb_746101cfcfdd, kb_6093c1a5b94a — Bat expenditure and failed progression/cost return behaviour.
- kb_7533a47ab76c, kb_6444f1e3301e, kb_bb021012fad6 — historical 200-chapter count; retain as a dated snapshot.
- kb_04dee8cf6213, kb_7569ed8263f4, kb_9ca6ffeaa64c — chapter and segment rewards.
- kb_6ebb7606331c, kb_401678e1975b — progression structure, monster encounters, checkpoints and bosses.
- kb_6874a04e0899, kb_214056339eee — boss strength requirements; inspect which record describes combined Strength and which describes Power before answering an exact boss check.
- kb_a79ca5c63418, kb_2a654364b7c6 — monster/checkpoint rewards and failed-attempt Bats recovery.
- kb_gd_strength_expedition, kb_71a9c2f01131 — Strength and Bat-cost progression advice.

### Masquerade / Маскарад
- kb_7c47591de823, kb_762e8ef6a7f7, kb_71a9c2f01128 — normal visit and Tour Map costs.
- kb_20c54efd9cf9, kb_7825b2940913, kb_2dcbc21bffd6, kb_eb3238534cb7, kb_58973b6b3e6b — Luck regeneration, thresholds and paid/nectar refill rules.
- kb_fdf9ca0610d2, kb_94c3eae73669, kb_98ce26a9f8f6 — location-specific Partner pools and unlocks.
- kb_0c5803c98dd5, kb_7741291e1444, kb_300b171d93b3 — Intimacy and encounter mechanics.
- kb_fa7c06ca6475, kb_71a9c2f01127, kb_d1635a071c53 — Nectar sinks and the Intellect/Spirit/Bats bottleneck.

**Story and recruitment:** official game description records the narrative premise, while exact unlock thresholds are held in separate Partner/Warden records. Don't collapse story lore into Masquerade mechanics.

## Chapter 43 — Практические разборы ситуаций

**Composite record:** kb_nocturne_encyclopedia_chapter_43

| Scenario | Existing atomic facts | Remaining distinction |
|---|---|---|
| 43.1 — high Spirit but too few Bats | kb_71a9c2f01127, kb_0ceb8cf5145a, kb_gd_resource_chain, kb_fa7c06ca6475, kb_71a9c2f01128 | Explain Spirit production, Nectar cost and Luck spending as a resource loop. Raising Spirit alone does not remove a Nectar bottleneck. |
| 43.2 — high Dominance but weak Fishing | kb_6bcd23404c7c, kb_71a9c2f01152, kb_7938599816e8, kb_cc4a87d14882, kb_dfb6eb3204c1, kb_c9a63b318a8b, kb_b2614cf126a3, kb_71a9c2f01129 | Check the selected Warden's Power and mode requirement. Profile Dominance is not a substitute for Fishing Power. |
| 43.3 — four strong Wardens but Rite of War loss | kb_8263564c5915, kb_0dbaf99241a2, kb_288e95ebffef, kb_2c4eebd9bad7, kb_37fdf6686dc1, kb_71a9c2f01163, kb_46ad265bd579; dedicated guide rite_of_war_team_building_and_roles_ru.md | The mode needs a wider roster, roles, map/object assignments and availability. Four high-stat Wardens do not replace guild coordination. |
| 43.4 — too many Books invested in one hero | kb_gd_book_priority, kb_gd_warden_selection, kb_gd_warden_reselect, kb_6a1dfc12f938, kb_34d5d612eb25, kb_1896d9e33976 | Compare attribute specialization, book denomination, Conclave Book bonus and cost of moving investment. |
| 43.5 — player wants to spend every reserve before an event | kb_gd_event_saving, kb_gd_book_priority, kb_gd_scripts_probabilistic and relevant event-scoring facts | Treat as an opportunity-cost recommendation, then verify which items actually score in the current event. |
| 43.6 — guild reward dispute | No atomic game-rule fact establishes a universal reward-distribution policy. | Keep transparent logging and role agreement as governance advice, not a claim about a built-in game mechanic. |
| 43.7 — player remembers an old Sinistria schedule | Official update history and Sinistria guide documents; current Calendar remains the live source. | Separate historical duration changes from the current server's actual start/end time. Do not infer the current calendar from a static fact. |

**Important:** the community chapter may remain the first strategic synthesis retrieved for this kind of question. The atomic facts above let the answer drill into individual causes without replacing the synthesis with a dry list.

## Chapter 47 — Протокол ответов и неопределённости

**Composite record:** kb_nocturne_encyclopedia_chapter_47

This is a documentation/policy chapter, not a gameplay mechanic. Keep it in editorial instructions and do not assign it to a game-mode domain. Its rejection from gameplay-domain classification does not delete the policy text.

## What is actually missing

1. Consolidate duplicate semantic facts where two Wiki pages repeat the same mechanic, but retain each source link and any differences in phrasing/version.
2. Recover the exact [Sxx] source-marker crosswalk in the encyclopedia chapters. Do not guess source IDs.
3. Add a dedicated atomic fact for an exact Fishing-specific Warden Power threshold/selection rule only if source material or current player evidence provides it; the generic statement “Fishing uses Power” is not a per-fish threshold.
4. Add exact guild reward-distribution mechanics only when current UI/event rules support them. Chapter 43.6 is mostly advice, not a built-in rule.
5. For current event schedule questions, prefer live/current calendar data or a dated player/server observation; static event facts explain mechanics, not whether an event is currently open.

## Runtime rule

NOCTURNE should continue using encyclopedia chapters as strategic synthesis. This crosswalk improves precision:
- answer naturally from the combined guide and atomic knowledge;
- use localized Russian game names first;
- keep the English name in parentheses only at first mention when useful;
- qualify a detail only when a real version, source conflict, server or event condition changes the recommendation;
- never treat an unfinished domain-review flag as a reason to ignore a useful community guide.
