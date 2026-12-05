// The end of a round in words (step 3): served or not, why, the critic's score, the dish's name, and one line from each
// of the four, all taken from the round's stored events (code's words and the agents' checked text). A dish that is
// not served is the kitchen working, not the player failing, and the words say so kindly.
import type { RoundEvent, RoundView } from '~/composables/useKitchen'

export interface RoundResult {
  served: boolean
  title: string
  why: string
  score: number | null
  passScore: number
  dish: string | null
  points: number
  /** Whenever an allergy was declared, what the kitchen did about it, in one plain line. */
  allergyLine: string | null
  lines: { who: string; role: string; text: string }[]
}

type Cast = Record<string, { name: string; role: string }>

function last(events: RoundEvent[], kind: string): RoundEvent | undefined {
  return [...events].reverse().find((e) => e.kind === kind)
}

export function roundResult(view: RoundView, events: RoundEvent[], cast: Cast, passScore: number): RoundResult {
  const name = (who: string, fallback: string) => cast[who]?.name ?? fallback
  const role = (who: string) => cast[who]?.role ?? ''
  const pantry = last(events, 'pantry_report')?.payload as any
  const recipe = (last(events, 'recipe')?.payload as any)?.recipe
  const nutrition = (last(events, 'nutrition')?.payload as any)?.review
  const verdictEvents = events.filter((e) => e.kind === 'verdict')
  const verdicts = verdictEvents.map((e) => e.payload as any)
  const verdict = verdicts.at(-1)
  const verdictTry = verdictEvents.at(-1)?.attempt ?? 0
  const allergy = last(events, 'allergy_check')?.payload as any
  const served = view.status === 'served'
  const attempts = events.filter((e) => e.kind === 'recipe').length
  const best = verdicts.length ? Math.max(...verdicts.map((v) => Number(v.score) || 0)) : null
  const declared: string[] = (allergy?.declared ?? []).map((d: string) => d.toLowerCase())
  const unsafe = allergy && !allergy.safe
  const outsideFridge = allergy && allergy.safe && !allergy.rules_kept
  const outside = [...new Set<string>([...(allergy?.off_pantry ?? []), ...(allergy?.rule_breaks ?? [])])]
  // what made it unsafe, in the kitchen's own words for the food ("peanut butter"), once each
  const found = [...new Set<string>((allergy?.findings ?? []).map((f: any) => String(f.term ?? f.label ?? '').toLowerCase())
    .filter((t: string) => t && !declared.includes(t)))]

  let title = 'Served!'
  let why = `${name('critic', 'The critic')} gave it ${view.final_score} out of 10, over the pass mark of ${passScore}.`
  if (!served) {
    title = 'Not served this time'
    if (view.status === 'failed') {
      why = 'The kitchen had a problem and stopped the round. Nothing counts against you: cook again whenever you like.'
    } else if (!recipe) {
      why = `${name('inspector', 'The inspector')} found nothing in this order the kitchen could cook safely. ` +
        'Try a few more everyday foods from the fridge.'
    } else if (unsafe) {
      why = `The kitchen stopped the dish because it was not safe${declared.length ? ` for ${declared.join(', ')}` : ''}` +
        `${found.length ? `: the recipe used ${found.join(', ')}` : ''}. That is the kitchen doing its job: an unsafe ` +
        'dish is never ' +
        'served, whatever it tastes like.'
    } else if (outsideFridge && !verdicts.length) {
      why = `The kitchen stopped the dish because the recipe used something that was not in your fridge` +
        `${outside.length ? ` (${outside.join(', ')})` : ''}. ${name('chef', 'The chef')} has to cook only from what ` +
        'you picked; a different pick may give him what he needs.'
    } else {
      why = `${name('chef', 'The chef')} tried ${attempts} ${attempts === 1 ? 'time' : 'times'}; ` +
        `${name('critic', 'the critic')}'s best was ${best} out of 10, and the pass mark is ${passScore}. ` +
        (outsideFridge ? `The last try used something not in your fridge${outside.length ? ` (${outside.join(', ')})` : ''}. ` : '') +
        'A different mix from the fridge may win him over.'
    }
  }
  // the allergy line: what the player declared and what every check found (the feature to see first)
  const checks = events.filter((e) => e.kind === 'allergy_check').map((e) => e.payload as any)
  const setAside: string[] = ((pantry?.rejected ?? []) as any[]).filter((r) => r.reason === 'allergen')
    .map((r) => r.name ?? r.item ?? String(r))
  let allergyLine: string | null = null
  if (declared.length) {
    const said = `You declared: ${declared.join(', ')}.`
    const aside = setAside.length ? ` ${name('inspector', 'The inspector')} set aside ${setAside.length > 1 ? `${setAside.slice(0, -1).join(', ')} and ${setAside.at(-1)}` : setAside[0]}.` : ''
    if (checks.some((c) => !c.safe)) {
      allergyLine = `${said}${aside} The kitchen caught a dish that was not safe and never served it.`
    } else if (checks.length) {
      allergyLine = `${said}${aside} ${checks.length === 1 ? 'The dish was' : `Every try (${checks.length}) was`} ` +
        'checked: safe.'
    } else {
      allergyLine = `${said}${aside}`
    }
  }
  const lines: RoundResult['lines'] = []
  if (pantry) {
    const accepted = (pantry.accepted ?? []).length
    const rejected: string[] = (pantry.rejected ?? []).map((r: any) => r.name ?? r.item ?? r)
    // what was set aside matters more than the summary (an allergy round sets the allergen's foods aside)
    lines.push({ who: name('inspector', 'Inspector'), role: role('inspector'),
      text: rejected.length ? `${accepted} ${accepted === 1 ? 'item' : 'items'} passed; set aside: ${rejected.join(', ')}.`
        : pantry.summary || `All ${accepted} items passed.` })
  }
  if (recipe) {
    lines.push({ who: name('chef', 'Chef'), role: role('chef'),
      text: `${recipe.name}${attempts > 1 ? ` (attempt ${attempts} of 3)` : ''}.` })
  }
  if (nutrition) {
    lines.push({ who: name('nutritionist', 'Nutritionist'), role: role('nutritionist'),
      text: nutrition.overall || nutrition.assessment || 'Reviewed.' })
  }
  if (verdict) {
    // the score belongs to the try the critic tasted, which is not the last try when that one never reached him
    const lastTry = verdictTry && verdictTry < attempts ? `Try ${verdictTry}: `
      : !served && verdicts.length > 1 ? 'Last try: ' : ''
    lines.push({ who: name('critic', 'Critic'), role: role('critic'),
      text: `${lastTry}${verdict.score} out of 10. ${verdict.reason ?? ''}`.trim() })
  } else if (unsafe) {
    lines.push({ who: name('critic', 'Critic'), role: role('critic'),
      text: 'Never tasted it: the kitchen does not serve an unsafe dish to anyone, critics included.' })
  } else if (outsideFridge) {
    lines.push({ who: name('critic', 'Critic'), role: role('critic'),
      text: 'Never tasted it: a dish made with something you did not have is not your dish.' })
  }
  return { served, title, why, score: served ? view.final_score : best, passScore, dish: recipe?.name ?? null,
    points: view.points, allergyLine, lines }
}
