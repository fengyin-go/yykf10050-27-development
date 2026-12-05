/** 违约金核定流程接口：条款、审批、金额解释、人工复核签核与回查。 */
import { request } from './client'

export type WorkflowResult<T = Record<string, unknown>> = {
  ok: boolean
  message: string
  entry?: T
}

export type ExplanationVersion = {
  版本号: number
  口径: string
  采用天数: number
  金额: number
  起算依据: string
  原文位置: string
  采用审批: number | null
  含疑义起始日: boolean
  说明: string
}

export type SignSnapshot = {
  签核金额: number
  采用审批编号: string
  采用审批id: number
  计费天数: number
  起算依据: string
  原文位置: string
  解释版本号: number
  待批更正编号: string | null
} | null

export type AmountConclusion = {
  id: number
  结论编号: string
  条款编号: string
  责任主体: string
  当前状态: string
  日费: number
  封顶金额: number
  采用天数: number | null
  估算金额: number | null
  核定金额: number | null
  当前版本: number
  阻塞申请: string | null
  签核快照: SignSnapshot
  解释版本: ExplanationVersion[]
  人工认定事项: string
  复核编号?: string
  待办编号?: string
}

export type ApprovalRow = {
  id: number
  审批编号: string
  条款编号: string
  责任主体: string
  起算依据: string
  原文位置: string
  计费天数: number
  未批准起算日: string
  申请类型: string
  status: string
}

export type SettlementTodo = {
  id: number
  待办编号: string
  结论编号: string
  条款编号: string
  责任主体: string
  待办状态: string
  预计金额: number | null
  已核对预计金额: boolean
  签核金额: number | null
  采用审批: number | null
  阻塞申请: string | null
}

export type TraceDetail = {
  结论编号: string
  条款编号: string
  责任主体: string
  条款原文位置: string
  人工认定事项: string
  日费: number
  封顶金额: number
  当前状态: string
  解释版本: ExplanationVersion[]
  签核快照: SignSnapshot
  审批记录: Array<Record<string, unknown>>
  复核待办: SettlementTodo
}

export type SettledItem = {
  结论编号: string
  责任主体: string
  签核金额: number
  签核快照: SignSnapshot
}

async function post<T>(path: string, values: Record<string, unknown> = {}): Promise<WorkflowResult<T>> {
  const response = await request(path, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  if (!response.ok) throw new Error('违约金流程请求失败')
  return (await response.json()) as WorkflowResult<T>
}

async function getJson<T>(path: string): Promise<T> {
  const response = await request(path)
  if (!response.ok) throw new Error('违约金流程数据读取失败')
  return (await response.json()) as T
}

export const penaltyApi = {
  listClauses: () => getJson<{ items: Record<string, unknown>[] }>('/api/penalty_clause?size=200'),
  listApprovals: () => getJson<{ items: ApprovalRow[] }>('/api/penalty_approval?size=200'),
  listConclusions: () => getJson<{ items: AmountConclusion[] }>('/api/penalty_amount?size=200'),
  listTodos: () => getJson<{ items: SettlementTodo[] }>('/api/penalty_settlement?size=200'),

  registerClause: (values: Record<string, unknown>) => post('/api/penalty-workflow/clauses', values),
  submitApproval: (values: Record<string, unknown>) => post('/api/penalty-workflow/approvals', values),
  decideApproval: (id: number, approve: boolean) =>
    post(`/api/penalty-workflow/approvals/${id}/decide`, { approve }),

  createConclusion: (values: Record<string, unknown>) =>
    post('/api/penalty-workflow/conclusions', values),
  estimate: (id: number, values: Record<string, unknown>) =>
    post(`/api/penalty-workflow/conclusions/${id}/estimate`, values),
  check: (id: number, values: Record<string, unknown>) =>
    post(`/api/penalty-workflow/conclusions/${id}/check`, values),
  sign: (id: number) => post(`/api/penalty-workflow/conclusions/${id}/sign`),
  hold: (id: number, values: Record<string, unknown> = {}) =>
    post(`/api/penalty-workflow/conclusions/${id}/hold`, values),
  resume: (id: number) => post(`/api/penalty-workflow/conclusions/${id}/resume`),
  supplement: (id: number, values: Record<string, unknown>) =>
    post(`/api/penalty-workflow/conclusions/${id}/supplement`, values),

  trace: (id: number) =>
    getJson<{ ok: boolean; message: string; detail: TraceDetail | null }>(
      `/api/penalty-workflow/conclusions/${id}/trace`,
    ),
  settled: (clauseCode: string, subject?: string) =>
    getJson<{ ok: boolean; items: SettledItem[] }>(
      `/api/penalty-workflow/clauses/${encodeURIComponent(clauseCode)}/settled`
      + (subject ? `?subject=${encodeURIComponent(subject)}` : ''),
    ),
}
