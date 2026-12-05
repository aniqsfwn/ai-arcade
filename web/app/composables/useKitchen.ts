// Fridge Wars through the arcade API: the gateway forwards /api/games/kitchen/games/... to the kitchen service.

export interface FridgeItem {
  id: string
  name: string
  shelf: string
  quantity: number
  unit: string
  canonical: string
  category: string
  model: string
  allergens: string[]
}

export interface KitchenAllergen {
  id: string
  label: string
}

export interface KitchenRules {
  pass_score: number
  max_score: number
  max_redos: number
  min_ingredients: number
  max_ingredients: number
  max_allergies: number
  stages: string[]
  cast: Record<string, { name: string; role: string }>
}

export interface KitchenCatalogue {
  fridge: FridgeItem[]
  allergens: KitchenAllergen[]
  units: string[]
  rules: KitchenRules
}

export interface KitchenIngredient {
  name: string
  quantity?: number
  unit?: string
}

export interface RoundEvent {
  seq: number
  at: number
  kind: string
  stage: string
  attempt: number
  payload: Record<string, unknown>
}

export interface RoundView {
  id: string
  status: string
  stage: string
  attempts: number
  redos_used: number
  redos_left: number
  draft: { ingredients?: KitchenIngredient[]; allergies?: string[] }
  request: Record<string, unknown> | null
  events: RoundEvent[]
  outcome: string | null
  final_score: number | null
  points: number
  error: string | null
  resumed?: boolean
}

export const FINISHED = ['served', 'refused', 'failed']

export function useKitchen() {
  const { call } = useApi()
  const base = 'games/kitchen/games'
  return {
    catalogue: () => call<KitchenCatalogue>(`${base}/catalogue`),
    /** The player's rounds and the one in progress, if any (a read: it never counts as a new round). */
    list: () => call<{ games: { id: string, status: string }[], active: string | null }>(base),
    /** The player's round in progress, or a new one (the service keeps at most one open round per player). */
    open: () => call<RoundView>(base, { method: 'POST' }),
    round: (id: string, after = 0) => call<RoundView>(`${base}/${id}${after > 0 ? `?after=${after}` : ''}`),
    saveDraft: (id: string, ingredients: KitchenIngredient[], allergies: string[]) =>
      call<{ saved: boolean }>(`${base}/${id}/draft`, { method: 'POST', body: { ingredients, allergies } }),
    cook: (id: string, ingredients: KitchenIngredient[], allergies: string[]) =>
      call<RoundView>(`${base}/${id}/cook`, { method: 'POST', body: { ingredients, allergies } }),
  }
}
