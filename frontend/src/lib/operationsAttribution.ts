import type { PathTree, SectionInstance, WellPath } from './drillingPaths'
import type { OpsBlock } from './operations'
import { formatWatDateTime, parseInstant } from './time'

export type OpsAttribution = Pick<OpsBlock, 'path_id' | 'section_instance_id'>
export type OpsPlacement = OpsAttribution & Pick<OpsBlock, 'hole_section_id'>

export const isAttributed = (selection: OpsAttribution) => Boolean(selection.path_id || selection.section_instance_id)
export const ATTRIBUTED_SUMMARY_NOTE = 'Totals use matching saved activity and surveys only. Report headers and narratives describe the whole report. Programme comparisons and whole-day gaps are not available for this selection.'

export function matchesSummaryAttribution(selection: OpsAttribution, result: OpsAttribution) {
  return (selection.path_id || null) === (result.path_id || null)
    && (selection.section_instance_id || null) === (result.section_instance_id || null)
}

/** Identity for draft replacement. Omit unknown fields; do not turn them into clears. */
export function activitySaveIdentity(block: Pick<OpsBlock, 'id'> & OpsAttribution) {
  return {
    block_id: block.id.startsWith('new-') ? null : block.id,
    path_id: block.path_id,
    section_instance_id: block.section_instance_id,
  }
}

export const pathName = (tree: PathTree | null, id?: string | null) =>
  id ? tree?.paths.find(path => path.id === id)?.path_code || id : 'Unassigned path'

export const occurrenceName = (tree: PathTree | null, id?: string | null) =>
  id ? tree?.sections.find(section => section.id === id)?.wb_code || id : 'No occurrence'

export function pathOption(path: WellPath) {
  return `${path.path_code} · ${path.status.replaceAll('_', ' ')}${path.decision_at ? ` · decision ${formatWatDateTime(path.decision_at)}` : ''}`
}

export function occurrenceOption(tree: PathTree, section: SectionInstance, masterLabel?: string) {
  return [pathName(tree, section.path_id), section.wb_code, masterLabel, section.execution_state].filter(Boolean).join(' · ')
}

/** Use the line instant where a decision is known. Do not equate verification dates with effective dates. */
export function selectableActivityPath(path: WellPath, startedAt: string) {
  const started = parseInstant(startedAt)
  const decision = parseInstant(path.decision_at)
  return path.status !== 'cancelled' && !(started && decision && started < decision)
}

export function placementForOccurrence(occurrence: SectionInstance): OpsPlacement {
  return { path_id: occurrence.path_id, section_instance_id: occurrence.id, hole_section_id: occurrence.hole_section_id }
}
