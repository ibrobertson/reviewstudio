export type FeedbackRoute = {
  routing: 'human' | 'checkout' | 'poster' | 'default' | 'unassigned'
  round_live: boolean
  next_action: string
  next_step: string
}

export function recipientLabel(item: FeedbackRoute, agent?: string) {
  if (item.routing === 'human') return 'Human checkout'
  if (!agent) return 'No producer assigned'
  const source = { checkout: 'Checkout', poster: 'Submitted by', default: 'Default producer', unassigned: 'Unassigned' }
  return source[item.routing] + ' · ' + agent
}
