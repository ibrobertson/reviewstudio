import { workStatus } from './workStatus'
import { Lock } from 'lucide-react'
import type { ClaimItem } from '../types'

export function holderLabel(claim: ClaimItem) {
  return claim.claimed_by_username ? '@' + claim.claimed_by_username : claim.claimed_by_name
}

export function CheckoutTag({ claim }: { claim: ClaimItem }) {
  const details = [claim.claimed_by_name, claim.agent_name, claim.branch].filter(Boolean).join(' · ')
  return (
    <span className={`pill checkout-tag ${workStatus(claim.card?.status || claim.checkout_status).tone}`}
      title={`${workStatus(claim.card?.status || claim.checkout_status).label} · Checked out by ${details}`}>
      <Lock size={11} aria-hidden /> {holderLabel(claim)}
    </span>
  )
}
