import { AlertTriangle, CheckCheck, CircleCheck, ClipboardCheck, Clock3, FileQuestion, Folder,
  GitMerge, Lightbulb, OctagonMinus, Play, RotateCcw, Send, Users, type LucideIcon } from 'lucide-react'

export const checkoutStatuses = {
  checked_out: {label:'Checked Out', tone:'blue', icon:Folder},
  answered: {label:'Answered', tone:'teal', icon:CheckCheck},
  pow_wow: {label:'Pow Wow', tone:'purple', icon:Users},
  stuck: {label:'Stuck', tone:'amber', icon:AlertTriangle},
  awaiting_review: {label:'Awaiting Review', tone:'blue', icon:Clock3},
  changes_requested: {label:'Changes Requested', tone:'amber', icon:RotateCcw},
  approved: {label:'Approved', tone:'green', icon:CircleCheck},
  merge_queue: {label:'Merge Queue', tone:'purple', icon:GitMerge},
  merged: {label:'Complete (Merged)', tone:'teal', icon:CheckCheck},
}
export const workStatuses: Record<string, {label:string; tone:string; icon:LucideIcon}> = {
  ...checkoutStatuses,
  awaiting_producer: {label:'Awaiting Producer', tone:'blue', icon:Clock3},
  awaiting_check: {label:'Needs a Check', tone:'amber', icon:ClipboardCheck},
  ready_to_integrate: {label:'Ready to Integrate', tone:'purple', icon:GitMerge},
  blocked: {label:'Blocked', tone:'red', icon:OctagonMinus},
  running: {label:'Running', tone:'green', icon:Play},
  run_unconfirmed: {label:'Run Unconfirmed', tone:'amber', icon:Clock3},
  in_progress: {label:'In Progress', tone:'amber', icon:Clock3},
  claimed: {label:'Assigned', tone:'purple', icon:Users},
  ready: {label:'Ready', tone:'green', icon:Send},
  proposed: {label:'Proposed', tone:'amber', icon:Lightbulb},
  done: {label:'Done', tone:'green', icon:CircleCheck},
  untracked: {label:'Untracked', tone:'gray', icon:FileQuestion},
}

export function workStatus(key?: string | null) {
  return key && Object.hasOwn(workStatuses, key) ? workStatuses[key] : checkoutStatuses.stuck
}
