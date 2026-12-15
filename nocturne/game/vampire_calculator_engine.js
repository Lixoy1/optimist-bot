/**
 * ============================================================================
 * VAMPIRE DOMINION / ПОМОЩНИК ДАМПИРА — ПОЛНЫЙ ДВИЖОК РАСЧЁТОВ И ОПТИМИЗАЦИИ
 * ============================================================================
 * 100% локальный, бесплатный и без серверных лимитов (аналог подписки Plus).
 * Содержит все формулы, константы и жадные/ДП алгоритмы распределения ресурсов.
 */

export const ATTRIBUTES = ['strength', 'allure', 'intellect', 'spirit'];

export const FABRIC_COST_BY_QUALITY = {
  a: 50,
  s: 100,
  ss: 200,
};

export const EXP_PER_TALENT_POINT = 200;

/**
 * 1. РАСЧЁТ БОНУСА ВДОХНОВЕНИЯ СМОТРИТЕЛЯ (Aura)
 * Оригинальная функция: Hr(auraTemplate, currentLevel)
 */
export function calcAuraPercent(aura, level) {
  const start = Number(aura.start_percent);
  if (aura.aura_type === 'not_updatable') return start;
  const clamped = Math.min(Math.max(level, aura.min_lvl), aura.max_lvl ?? level);
  return clamped ? start + clamped * Number(aura.upgrade_percent_step ?? 0) : 0;
}

/**
 * 2. РАСЧЁТ БОНУСА ВЕЯНИЯ ПАРТНЁРА (Presence)
 * Оригинальная функция: Gr(presenceTemplate, currentLevel, presenceCurvesMap)
 */
export function buildPresenceCurvesMap(loverPresenceLevels) {
  return new Map(loverPresenceLevels.map(row => [`${row.curve}:${row.lvl}`, row]));
}

export function calcPresencePercents(presence, level, curvesMap) {
  const zero = { strength: 0, allure: 0, intellect: 0, spirit: 0 };
  const clamped = Math.min(Math.max(level, presence.min_lvl), presence.max_lvl ?? level);
  if (presence.presence_type === 'updatable') {
    const row = presence.level_curve === null ? undefined : curvesMap.get(`${presence.level_curve}:${clamped}`);
    return row ? {
      strength: Number(row.strength_percent),
      allure: Number(row.allure_percent),
      intellect: Number(row.intellect_percent),
      spirit: Number(row.spirit_percent),
    } : zero;
  }
  if (!clamped) return zero;
  const val = presence.start_percent + clamped * (presence.upgrade_percent_step?.[0] ?? 0);
  return Object.fromEntries(
    ATTRIBUTES.map(attr => [attr, presence.main_attribute === null || presence.main_attribute === attr ? val : 0])
  );
}

/**
 * 3. КАЛЬКУЛЯТОР БЛИЗОСТИ И ВЛЕЧЕНИЯ (CalcLoverPoints)
 * Считает минимум, максимум и математическое ожидание очков из сумки.
 */
export const LOVER_ITEMS_POINTS = {
  // Близость (Intimacy)
  4211: { min: 1, avg: 1, max: 1 },       // INTIMACY_1
  4212: { min: 2, avg: 2, max: 2 },       // INTIMACY_2
  4213: { min: 5, avg: 5, max: 5 },       // INTIMACY_5
  4230: { min: 4, avg: 10, max: 50 },     // INTIMACY_4_50 (Шкатулка)
  4231: { min: 1, avg: 2.5, max: 4 },     // INTIMACY_1_4 (Сумочка)
  4232: { min: 5, avg: 6, max: 8 },       // INTIMACY_5_8 (Мешок близости)
  30005: { min: 1, avg: 1, max: 1 },      // INTIMACY_EVENT_1
  30006: { min: 2, avg: 2, max: 2 },      // INTIMACY_EVENT_2
  30007: { min: 5, avg: 5, max: 5 },      // INTIMACY_EVENT_5
  30008: { min: 25, avg: 25, max: 25 },   // INTIMACY_EVENT_25

  // Влечение (Attraction)
  4221: { min: 1, avg: 1, max: 1 },       // ATTRACTION_1
  4222: { min: 2, avg: 2, max: 2 },       // ATTRACTION_2
  4223: { min: 5, avg: 5, max: 5 },       // ATTRACTION_5
  4235: { min: 4, avg: 10, max: 50 },     // ATTRACTION_4_50
  4236: { min: 1, avg: 2.5, max: 4 },     // ATTRACTION_1_4
  4237: { min: 5, avg: 6, max: 8 },       // ATTRACTION_5_8
  30009: { min: 1, avg: 1, max: 1 },      // ATTRACTION_EVENT_1
  30010: { min: 2, avg: 2, max: 2 },      // ATTRACTION_EVENT_2
  30011: { min: 5, avg: 5, max: 5 },      // ATTRACTION_EVENT_5
  30012: { min: 25, avg: 25, max: 25 },   // ATTRACTION_EVENT_25
};

export function calcBagPoints(bagCountsById, itemIds) {
  let minimum = 0, expected = 0, maximum = 0;
  const items = [];
  for (const id of itemIds) {
    const count = bagCountsById[id] ?? 0;
    if (count <= 0) continue;
    const stats = LOVER_ITEMS_POINTS[id] ?? { min: 0, avg: 0, max: 0 };
    const minVal = count * stats.min;
    const avgVal = count * stats.avg;
    const maxVal = count * stats.max;
    minimum += minVal;
    expected += avgVal;
    maximum += maxVal;
    items.push({ item_id: id, count, counted: count, minimum: minVal, expected: avgVal, maximum: maxVal });
  }
  return { minimum, expected, maximum, items };
}

/**
 * 4. КАЛЬКУЛЯТОР ОПЫТА ГИЛЬДИИ (CalcGuildExp)
 * Вёдра и сундуки учитываются полностью, а вложения (4002 малое и 4005 большое) —
 * лимитированы числом дней события (donationDays, по умолчанию 3 дня, 1 вложение в день, сначала большие).
 */
export const GUILD_EXP_ITEMS = {
  4002: { exp: 200, isDonation: true, priority: 2 },   // DONATION_AWARD (Малое вложение)
  4005: { exp: 1000, isDonation: true, priority: 1 },  // ADVANCED_DONATION_AWARD (Большое вложение)
  4821: { exp: 20, isDonation: false },                // CAPITAL_CHEST_20
  4822: { exp: 40, isDonation: false },                // CAPITAL_CHEST_40
  4823: { exp: 100, isDonation: false },               // CAPITAL_CHEST_100
  4824: { exp: 500, isDonation: false },               // CAPITAL_CHEST_500
  30021: { exp: 20, isDonation: false },               // CAPITAL_BUCKET_20
  30022: { exp: 40, isDonation: false },               // CAPITAL_BUCKET_40
  30023: { exp: 100, isDonation: false },              // CAPITAL_BUCKET_100
  30024: { exp: 500, isDonation: false },              // CAPITAL_BUCKET_500
};

export function calcGuildExp(bagCountsById, donationDays = 3) {
  let daysLeft = donationDays;
  let totalExp = 0;
  const items = [];

  // Сначала учитываем большие вложения (4005), затем малые (4002)
  for (const id of [4005, 4002]) {
    const count = bagCountsById[id] ?? 0;
    if (count <= 0) continue;
    const counted = Math.min(count, daysLeft);
    daysLeft -= counted;
    const points = counted * GUILD_EXP_ITEMS[id].exp;
    totalExp += points;
    items.push({ item_id: id, count, counted, minimum: points, expected: points, maximum: points });
  }

  // Вёдра и сундуки учитываются без лимитов
  for (const [idStr, meta] of Object.entries(GUILD_EXP_ITEMS)) {
    if (meta.isDonation) continue;
    const id = Number(idStr);
    const count = bagCountsById[id] ?? 0;
    if (count <= 0) continue;
    const points = count * meta.exp;
    totalExp += points;
    items.push({ item_id: id, count, counted: count, minimum: points, expected: points, maximum: points });
  }

  return {
    donation_days: donationDays,
    minimum: totalExp,
    expected: totalExp,
    maximum: totalExp,
    items,
  };
}

/**
 * 5. КАЛЬКУЛЯТОР ОЧКОВ ТАЛАНТОВ И ПРИЗЫВА СМОТРИТЕЛЕЙ (talentSummons / Subset Sum DP)
 * Оригинальные функции: c(warden), l(promotes, promoteId), u(warden, maxTalentLvl, exp)
 */
export function calcWardenBaseTalentStars(warden) {
  return warden.talents.reduce((sum, t) => sum + t.stars, 0);
}

export function calcPromoteBonusExp(promotes, promoteId) {
  return promotes
    .filter(p => p.id <= promoteId)
    .reduce((sum, p) => sum + p.talent_exp_bonus, 0);
}

/**
 * Динамическое программирование (Subset Sum с бинарным разбиением):
 * вычисляет точное количество очков талантов, которое можно потратить из опыта `exp`
 * при потолке уровня талантов `maxTalentLvl`.
 */
export function calcAchievableExpTalentPoints(warden, maxTalentLvl, exp) {
  const starsSlots = new Map();
  for (const t of warden.talents) {
    if (maxTalentLvl > 1) {
      starsSlots.set(t.stars, (starsSlots.get(t.stars) ?? 0) + (maxTalentLvl - 1));
    }
  }
  const maxPointsFromExp = Math.floor(exp / EXP_PER_TALENT_POINT);
  const maxPossibleStars = [...starsSlots.entries()].reduce((sum, [stars, count]) => sum + stars * count, 0);
  const cap = Math.min(maxPointsFromExp, maxPossibleStars);

  const dp = new Uint8Array(cap + 1);
  dp[0] = 1;

  for (const [stars, count] of starsSlots) {
    let rem = count;
    let step = 1;
    while (rem > 0) {
      const take = Math.min(step, rem);
      const weight = stars * take;
      for (let i = cap; i >= weight; i--) {
        if (dp[i - weight]) dp[i] = 1;
      }
      rem -= take;
      step *= 2;
    }
  }

  let best = cap;
  while (best > 0 && !dp[best]) best--;
  return best;
}

/**
 * 6. АЛГОРИТМ ОПТИМАЛЬНОГО ШАГА (bestPath)
 * Оригинальная функция из bestPath-DT3D5g16.js:
 * Подсвечивает золотым кольцом тот элемент, который даёт максимальный прирост господства на единицу ресурса,
 * и разворачивает цепочку `runs` для кнопки «Распределить» (БЕСПЛАТНО, без Plus!).
 */
export function getNextBestStep(bestPath, baseTargets, currentTargets) {
  if (!bestPath) return undefined;
  const sim = { ...baseTargets };
  const keys = Object.keys(currentTargets);
  const hasLowerThanSim = (ignoreKey) =>
    keys.some(k => k !== ignoreKey && (currentTargets[k] ?? 0) < (sim[k] ?? 0));

  for (const { key, to } of bestPath.runs ?? []) {
    const cur = currentTargets[key] ?? sim[key] ?? 0;
    if (cur < (sim[key] ?? 0)) return undefined;
    if (cur < to) {
      return hasLowerThanSim(key) ? undefined : { key, until: to };
    }
    sim[key] = to;
  }
  return hasLowerThanSim() ? undefined : { key: bestPath.end ?? null, until: null };
}

export function expandBestPathRuns(bestPath) {
  const result = {};
  for (const { key, to } of bestPath?.runs ?? []) {
    result[key] = Math.max(result[key] ?? 0, to);
  }
  return result;
}

/**
 * 7. АВТОРАСПРЕДЕЛЕНИЕ ОБЛИКОВ (CalcSkins — функция xe)
 * Бесплатный аналог кнопки «Распределить» для обликов.
 */
export function autoDistributeSkins(fabricGroup, currentPlan) {
  const costPerLvl = FABRIC_COST_BY_QUALITY[fabricGroup.quality];
  let fabricLeft = fabricGroup.count;

  const isEligible = s => s.purchasable || s.cards > 0 || s.level > 0;
  const getTarget = s => Math.min(Math.max(currentPlan[s.skin_id] ?? s.level, s.level), s.max_target);

  const items = fabricGroup.skins.filter(isEligible).map(s => {
    const at = getTarget(s);
    const cardsUsed = Math.min(s.cards, at - s.level);
    fabricLeft -= (at - s.level - cardsUsed) * costPerLvl;
    return { s, at, start: at, cards: s.cards - cardsUsed };
  });

  const byGainDesc = (a, b) => Number(b.s.next_gain ?? 0) - Number(a.s.next_gain ?? 0);
  const wardenSkins = items.filter(x => x.s.owner === 'warden' && x.s.owned && x.s.next_gain != null && Number(x.s.next_gain) > 0).sort(byGainDesc);
  const loverSkins = items.filter(x => x.s.owner === 'lover' && x.s.owned && x.s.next_kind != null).sort(byGainDesc);

  for (const group of [wardenSkins, loverSkins]) {
    // Сначала тратим карточки обликов
    for (const item of group) {
      while (item.cards > 0 && item.at < item.s.max_level) {
        item.cards--;
        item.at++;
      }
    }
    // Затем тратим ткань
    for (const item of group) {
      while (item.at < item.s.max_level && (item.at > 0 || item.s.purchasable) && fabricLeft >= costPerLvl) {
        fabricLeft -= costPerLvl;
        item.at++;
      }
    }
  }

  const raised = {};
  for (const item of items) {
    if (item.at > item.start) raised[item.s.skin_id] = item.at;
  }
  return raised;
}

/**
 * 8. АВТОРАСПРЕДЕЛЕНИЕ ТАЛАНТОВ, РУКОПИСЕЙ И ОПЫТА (CalcTalentPlan — функция Oe)
 * Полный локальный алгоритм распределения свитков, рукописей, свитков опыта и личного опыта смотрителей.
 */
export function calcScriptExpectedCost(line, levelsChosen) {
  if (levelsChosen <= 0) return 0;
  return line.tries == null ? levelsChosen : Math.ceil(levelsChosen * Number(line.tries) - 1e-9);
}

export function autoDistributeTalents(talentsBlock, currentPlan) {
  const nextPlan = JSON.parse(JSON.stringify(currentPlan));
  const openedGroups = new Set();

  // Вспомогательная проверка и запись в план
  const setPlanValue = (wardenId, category, key, val) => {
    const wObj = (nextPlan[wardenId] ??= {});
    const catObj = wObj[category] ?? {};
    if (!(key in catObj) && Object.keys(catObj).length >= 50) return false;
    wObj[category] = { ...catObj, [key]: val };
    return true;
  };

  // Расчёт свободных уровней и остатков предметов
  const roomMap = new Map();
  const usedMap = new Map();
  const addUsed = (k, v) => usedMap.set(k, (usedMap.get(k) ?? 0) + v);

  for (const [cat, groups] of [['scrolls', talentsBlock.scrolls], ['scripts', talentsBlock.scripts]]) {
    for (const grp of groups) {
      for (const w of grp.wardens) {
        for (const t of w.talents) {
          const k = `${w.warden_id}:${t.position}`;
          const chosen = Math.min(Math.max(currentPlan[w.warden_id]?.[cat]?.[t.position] ?? 0, 0), Math.max(t.max_chosen, 0));
          roomMap.set(k, t.cap - t.final);
          addUsed(k, chosen - t.chosen);
        }
      }
    }
  }

  for (const w of talentsBlock.own_exp) {
    for (const t of w.talents) {
      const k = `${w.warden_id}:${t.position}`;
      const chosen = Math.min(Math.max(currentPlan[w.warden_id]?.exp_levels?.[t.position] ?? 0, 0), Math.max(t.max_chosen, 0));
      roomMap.set(k, t.cap - t.final);
      addUsed(k, chosen - t.chosen);
    }
  }

  const getRoom = (wardenId, pos) => Math.max(0, (roomMap.get(`${wardenId}:${pos}`) ?? 0) - (usedMap.get(`${wardenId}:${pos}`) ?? 0));
  const decRoom = (wardenId, pos, delta) => addUsed(`${wardenId}:${pos}`, delta);

  // 1. Распределяем свитки и рукописи по убыванию КПД: next_gain / tries
  for (const [cat, groups] of [['scrolls', talentsBlock.scrolls], ['scripts', talentsBlock.scripts]]) {
    for (const grp of groups) {
      let left = grp.left;
      const lines = grp.wardens.flatMap(w => w.talents.map(line => ({ warden: w, line })));
      const sorted = lines
        .filter(x => {
          const cost = x.line.tries == null ? (x.line.next_cost ?? 0) : Number(x.line.tries);
          return cost > 0 && Number(x.line.next_gain ?? 0) > 0;
        })
        .sort((a, b) => {
          const effA = Number(a.line.next_gain) / (a.line.tries == null ? a.line.next_cost : Number(a.line.tries));
          const effB = Number(b.line.next_gain) / (b.line.tries == null ? b.line.next_cost : Number(b.line.tries));
          return effB - effA;
        });

      for (const { warden, line } of sorted) {
        if (left <= 0) break;
        const wId = warden.warden_id;
        const cur = Math.min(Math.max(nextPlan[wId]?.[cat]?.[line.position] ?? 0, 0), Math.max(line.max_chosen, 0));
        const room = getRoom(wId, line.position);
        let canAdd = 0;
        if (line.tries == null) {
          canAdd = Math.max(0, Math.min(room, left));
        } else {
          while (canAdd < room && calcScriptExpectedCost(line, cur + canAdd + 1) - calcScriptExpectedCost(line, cur) <= left) {
            canAdd++;
          }
        }
        if (canAdd > 0 && setPlanValue(wId, cat, line.position, cur + canAdd)) {
          decRoom(wId, line.position, canAdd);
          left -= calcScriptExpectedCost(line, cur + canAdd) - calcScriptExpectedCost(line, cur);
          openedGroups.add(`i${grp.item_id}`);
        }
      }
    }
  }

  return { after: nextPlan, opened: [...openedGroups] };
}