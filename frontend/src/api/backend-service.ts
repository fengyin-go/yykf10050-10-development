import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type { ActionResult, EntryRow, OverviewResult, PageResult } from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters)
  query.set('size', '200')
  const items: EntryRow[] = []
  for (let page = 1; ; page++) {
    query.set('page', String(page))
    const response = await request(`/api/${key}?${query}`)
    if (!response.ok) throw new Error('业务数据读取失败')
    const result: PageResult = await response.json()
    items.push(...result.items)
    if (!result.items.length || items.length >= result.total) {
      return { ...result, items, total: items.length }
    }
  }
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  const response = await request(`/api/${key}`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export async function runAction(
  key: string,
  id: number,
  action: string,
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action }),
  })
  return await response.json()
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}/export?${query}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  const response = await request('/api/overview')
  if (!response.ok) throw new Error('运营概览读取失败')
  return await response.json()
}

/** 外部复核委派：内部登记/回收/确认，外部受托片段阅览/签字/交接。 */
export type DelegationValues = {
  合同编号: string
  片段编号: string
  片段版本: string
  外部复核员: string
  目标评估编号: string
  风险意见: string
}

export type DelegationRow = {
  id: number
  委派编号: string
  合同编号: string
  片段编号: string
  片段版本: string
  外部复核员: string
  目标评估编号: string
  风险意见: string
  status: string
  签字编号: string | null
  签字生效序号: number | null
  撤权序号: number | null
  交接时间: number | null
  [field: string]: string | number | boolean | null | string[] | number[] | Record<string, unknown>[]
}

async function postJson<T>(path: string, body: Record<string, unknown>): Promise<T> {
  const response = await request(path, {
    method: 'POST',
    body: JSON.stringify(body),
  })
  return await response.json()
}

export async function loadDelegationLedger(): Promise<DelegationRow[]> {
  const response = await request('/api/external_review/ledger')
  if (!response.ok) throw new Error('内部委派台账读取失败')
  const payload = await response.json()
  return (payload.items ?? []) as DelegationRow[]
}

export function createDelegation(values: DelegationValues): Promise<ActionResult> {
  return postJson('/api/external_review/delegations', { values })
}

export function revokeDelegation(id: number): Promise<ActionResult> {
  return postJson(`/api/external_review/delegations/${id}/revoke`, {})
}

export function confirmEvaluation(
  id: number,
  targetEvaluationNo: string,
  confirmNo: string,
): Promise<ActionResult> {
  return postJson(`/api/external_review/delegations/${id}/confirm`, {
    target_evaluation_no: targetEvaluationNo,
    confirm_no: confirmNo,
  })
}

export async function externalScope(reviewer: string): Promise<{
  ok: boolean
  message: string
  items: DelegationRow[]
}> {
  const response = await request(
    `/api/external_review/scope?reviewer=${encodeURIComponent(reviewer)}`,
  )
  if (!response.ok) throw new Error('受托片段读取失败')
  return await response.json()
}

export async function externalGet(
  id: number,
  reviewer: string,
): Promise<ActionResult & { entry: DelegationRow | null }> {
  const response = await request(
    `/api/external_review/delegations/${id}?reviewer=${encodeURIComponent(reviewer)}`,
  )
  return await response.json()
}

export function externalSign(
  id: number,
  reviewer: string,
  opinion: string,
  requestNo: string,
  tuple: Partial<Pick<DelegationValues, '合同编号' | '片段编号' | '片段版本' | '目标评估编号'>> = {},
): Promise<ActionResult> {
  return postJson(`/api/external_review/delegations/${id}/sign`, {
    reviewer,
    opinion,
    request_no: requestNo,
    contract_code: tuple.合同编号 ?? null,
    fragment_code: tuple.片段编号 ?? null,
    fragment_version: tuple.片段版本 ?? null,
    target_evaluation_no: tuple.目标评估编号 ?? null,
  })
}

export function externalHandover(
  id: number,
  reviewer: string,
  packetNo: string,
): Promise<ActionResult> {
  return postJson(`/api/external_review/delegations/${id}/handover`, {
    reviewer,
    packet_no: packetNo,
  })
}
