<template>
  <section class="page" data-module="penalty-workflow">
    <header class="page-head">
      <div>
        <h2>违约金核定</h2>
        <p class="page-desc">
          起算日缺失、原文中断与计费解释疑义走人工认定；估算可引用未批起始日，签核只认已批准审批，
          同一条款按责任主体独立核定，估算与核定均遵守封顶。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn" type="button" @click="reload">刷新数据</button>
      </div>
    </header>

    <p v-if="message" class="error-text" :class="{ 'ok-text': lastOk }">{{ message }}</p>

    <div class="stat-row">
      <article class="stat-card">
        <span class="stat-label">金额结论</span>
        <strong class="stat-value">{{ conclusions.length }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">待复核待办</span>
        <strong class="stat-value">{{ pendingTodos }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">已签核</span>
        <strong class="stat-value">{{ signedCount }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">待批审批</span>
        <strong class="stat-value">{{ pendingApprovals }}</strong>
      </article>
    </div>

    <!-- 条款登记 -->
    <section class="panel">
      <h3>违约金条款与人工认定</h3>
      <div class="table-scroll">
        <table class="data-table">
          <thead>
            <tr>
              <th>条款编号</th><th>责任主体</th><th>日费</th><th>封顶金额</th>
              <th>人工认定事项</th><th>原文位置</th><th>状态</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in clauses" :key="String(row.id)">
              <td>{{ row.条款编号 }}</td>
              <td>{{ row.责任主体 }}</td>
              <td>{{ row.日费 }}</td>
              <td>{{ row.封顶金额 }}</td>
              <td class="wide-cell">{{ row.人工认定事项 }}</td>
              <td class="wide-cell">{{ row.原文位置 }}</td>
              <td>{{ row.status }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <form class="inline-form" @submit.prevent="submitClause">
        <input v-model="clauseForm.条款编号" placeholder="条款编号" required />
        <input v-model="clauseForm.责任主体" placeholder="责任主体" required />
        <input v-model.number="clauseForm.日费" type="number" placeholder="日费" required />
        <input v-model.number="clauseForm.封顶金额" type="number" placeholder="封顶金额" required />
        <input v-model="clauseForm.原文位置" placeholder="原文位置（回查锚点）" />
        <input v-model="clauseForm.人工认定事项" placeholder="人工认定事项：起算日缺失/原文中断/计费疑义" />
        <button class="btn primary" type="submit">登记条款</button>
      </form>
    </section>

    <!-- 起算审批 -->
    <section class="panel">
      <h3>起算审批（未批起始日只可估算，不可签核）</h3>
      <div class="table-scroll">
        <table class="data-table">
          <thead>
            <tr>
              <th>审批编号</th><th>条款</th><th>主体</th><th>类型</th><th>天数</th>
              <th>起算依据</th><th>原文位置</th><th>未批准起算日</th><th>状态</th><th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in approvals" :key="String(row.id)" :data-status="row.status">
              <td>{{ row.审批编号 }}</td>
              <td>{{ row.条款编号 }}</td>
              <td>{{ row.责任主体 }}</td>
              <td>{{ row.申请类型 }}</td>
              <td>{{ row.计费天数 }}</td>
              <td class="wide-cell">{{ row.起算依据 }}</td>
              <td class="wide-cell">{{ row.原文位置 }}</td>
              <td>{{ row.未批准起算日 || '—' }}</td>
              <td>{{ row.status }}</td>
              <td class="row-actions">
                <button v-if="row.status === '待批'" class="link" type="button" @click="decide(row.id, true)">批准</button>
                <button v-if="row.status === '待批'" class="link danger" type="button" @click="decide(row.id, false)">驳回</button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <form class="inline-form" @submit.prevent="submitApproval">
        <input v-model="approvalForm.条款编号" placeholder="条款编号" required />
        <input v-model="approvalForm.责任主体" placeholder="责任主体" required />
        <input v-model.number="approvalForm.计费天数" type="number" placeholder="计费天数" required />
        <input v-model="approvalForm.起算依据" placeholder="起算依据" required />
        <input v-model="approvalForm.原文位置" placeholder="原文位置" />
        <input v-model="approvalForm.未批准起算日" placeholder="未批准起算日（仅估算用）" />
        <select v-model="approvalForm.申请类型">
          <option value="初始">初始</option>
          <option value="更正">更正</option>
        </select>
        <button class="btn primary" type="submit">送审批</button>
      </form>
    </section>

    <!-- 金额结论与人工复核 -->
    <section class="panel">
      <h3>待解释金额结论与人工复核待办</h3>
      <form class="inline-form" @submit.prevent="submitConclusion">
        <input v-model="conclusionForm.条款编号" placeholder="条款编号" required />
        <input v-model="conclusionForm.责任主体" placeholder="责任主体" required />
        <button class="btn primary" type="submit">生成金额结论并写入复核待办</button>
      </form>

      <div v-for="row in conclusions" :key="String(row.id)" class="conclusion-card" :data-status="row.当前状态">
        <div class="conclusion-head">
          <strong>{{ row.结论编号 }}</strong>
          <span class="tag">{{ row.条款编号 }} / {{ row.责任主体 }}</span>
          <span class="tag status-tag">{{ row.当前状态 }}</span>
          <span v-if="row.阻塞申请" class="tag warn-tag">阻塞申请：{{ row.阻塞申请 }}</span>
        </div>
        <p class="muted">
          日费 {{ row.日费 }} ｜ 封顶 {{ row.封顶金额 }} ｜ 估算 {{ fmt(row.估算金额) }}
          ｜ 核定 {{ fmt(row.核定金额) }} ｜ 人工认定：{{ row.人工认定事项 || '—' }}
        </p>

        <div class="action-grid">
          <form class="inline-form" @submit.prevent="doEstimate(row.id)">
            <input v-model.number="estimateDraft[row.id].days" type="number" placeholder="疑义天数" required />
            <input v-model="estimateDraft[row.id].basis" placeholder="疑义起算依据/原文位置" />
            <button class="btn" type="submit">按疑义起始日估算</button>
          </form>
          <div class="btn-row">
            <button class="btn" type="button" @click="doCheck(row.id)">核对预计金额</button>
            <button class="btn primary" type="button" @click="doSign(row.id)">签核确认</button>
            <button class="btn warn" type="button" @click="doHold(row.id)">暂缓签核</button>
            <button class="btn" type="button" @click="doResume(row.id)">恢复待签</button>
          </div>
          <form class="inline-form" @submit.prevent="doSupplement(row.id)">
            <input v-model.number="supplementDraft[row.id].days" type="number" placeholder="补件天数" required />
            <input v-model="supplementDraft[row.id].basis" placeholder="补件起算依据" />
            <input v-model="supplementDraft[row.id].originalRef" placeholder="补件原文位置" />
            <button class="btn" type="submit">补件后重试（新增解释版）</button>
          </form>
          <button class="link" type="button" @click="doTrace(row.id)">回查原文位置与解释版本</button>
        </div>

        <table v-if="traces[row.id]" class="data-table version-table">
          <thead>
            <tr><th>版本</th><th>口径</th><th>天数</th><th>金额</th><th>起算依据</th><th>原文位置</th><th>疑义</th></tr>
          </thead>
          <tbody>
            <tr v-for="version in traces[row.id].解释版本" :key="version.版本号">
              <td>v{{ version.版本号 }}</td>
              <td>{{ version.口径 }}</td>
              <td>{{ version.采用天数 }}</td>
              <td>{{ version.金额 }}</td>
              <td class="wide-cell">{{ version.起算依据 }}</td>
              <td class="wide-cell">{{ version.原文位置 || '—' }}</td>
              <td>{{ version.含疑义起始日 ? '保留疑义' : '—' }}</td>
            </tr>
          </tbody>
        </table>
        <div v-if="traces[row.id]?.签核快照" class="snapshot-box">
          <strong>签核快照（不可改写）：</strong>
          金额 {{ traces[row.id]?.签核快照?.签核金额 }} ｜ 审批 {{ traces[row.id]?.签核快照?.采用审批编号 }}
          ｜ {{ traces[row.id]?.签核快照?.计费天数 }} 天 ｜ 原文 {{ traces[row.id]?.签核快照?.原文位置 }}
          <span v-if="traces[row.id]?.签核快照?.待批更正编号">
            ｜ 签核时待批更正：{{ traces[row.id]?.签核快照?.待批更正编号 }}
          </span>
        </div>
      </div>
    </section>

    <!-- 已结算查询 -->
    <section class="panel">
      <h3>已签核结算查询（暂缓与待签主体不在结果内）</h3>
      <form class="inline-form" @submit.prevent="querySettled">
        <input v-model="settledQuery.clause" placeholder="条款编号" required />
        <input v-model="settledQuery.subject" placeholder="责任主体（可空）" />
        <button class="btn primary" type="submit">查询已结算金额</button>
      </form>
      <ul class="settled-list">
        <li v-for="item in settledItems" :key="item.结论编号">
          {{ item.结论编号 }} ｜ 主体 {{ item.责任主体 }} ｜
          已签金额 {{ item.签核快照?.签核金额 ?? item.签核金额 }}
          ｜ 采用审批 {{ item.签核快照?.采用审批编号 }}
        </li>
        <li v-if="queried && !settledItems.length" class="muted">查不到已结算金额（可能处于暂缓/待签，或主体不匹配）</li>
      </ul>
    </section>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'

import {
  penaltyApi,
  type AmountConclusion,
  type ApprovalRow,
  type SettlementTodo,
  type SettledItem,
  type TraceDetail,
} from '@/api/penalty-service'

type ClauseRow = Record<string, unknown> & { id: number; status: string }

const clauses = ref<ClauseRow[]>([])
const approvals = ref<ApprovalRow[]>([])
const conclusions = ref<AmountConclusion[]>([])
const todos = ref<SettlementTodo[]>([])
const traces = reactive<Record<number, TraceDetail>>({})
const message = ref('')
const lastOk = ref(false)
const settledItems = ref<SettledItem[]>([])
const queried = ref(false)

const clauseForm = reactive({ 条款编号: '', 责任主体: '', 日费: 100, 封顶金额: 600, 原文位置: '', 人工认定事项: '' })
const approvalForm = reactive({
  条款编号: '', 责任主体: '', 计费天数: 8, 起算依据: '', 原文位置: '', 未批准起算日: '', 申请类型: '初始',
})
const conclusionForm = reactive({ 条款编号: '', 责任主体: '' })
const settledQuery = reactive({ clause: '', subject: '' })

const estimateDraft = reactive<Record<number, { days: number; basis: string }>>({})
const supplementDraft = reactive<Record<number, { days: number; basis: string; originalRef: string }>>({})

const pendingTodos = computed(() => todos.value.filter((row) => row.待办状态 !== '已签核').length)
const signedCount = computed(() => conclusions.value.filter((row) => row.当前状态 === '已签核').length)
const pendingApprovals = computed(() => approvals.value.filter((row) => row.status === '待批').length)

function fmt(value: number | null): string {
  return value === null || value === undefined ? '—' : String(value)
}

function notify(ok: boolean, text: string) {
  lastOk.value = ok
  message.value = text
}

function ensureDrafts(row: AmountConclusion) {
  estimateDraft[row.id] ??= { days: 10, basis: '' }
  supplementDraft[row.id] ??= { days: 4, basis: '', originalRef: '' }
}

async function reload() {
  try {
    const [clauseData, approvalData, amountData, todoData] = await Promise.all([
      penaltyApi.listClauses(),
      penaltyApi.listApprovals(),
      penaltyApi.listConclusions(),
      penaltyApi.listTodos(),
    ])
    clauses.value = clauseData.items as ClauseRow[]
    approvals.value = approvalData.items
    conclusions.value = amountData.items
    todos.value = todoData.items
    conclusions.value.forEach(ensureDrafts)
  } catch (error) {
    notify(false, error instanceof Error ? error.message : '数据读取失败')
  }
}

async function run(label: string, task: () => Promise<{ ok: boolean; message: string }>) {
  try {
    const result = await task()
    notify(result.ok, `${label}：${result.message}`)
    if (result.ok) await reload()
  } catch (error) {
    notify(false, error instanceof Error ? error.message : `${label}失败`)
  }
}

function submitClause() {
  void run('登记条款', () => penaltyApi.registerClause({ ...clauseForm }))
}

function submitApproval() {
  void run('送审批', () => penaltyApi.submitApproval({ ...approvalForm }))
}

function decide(id: number, approve: boolean) {
  void run(approve ? '批准审批' : '驳回审批', () => penaltyApi.decideApproval(id, approve))
}

function submitConclusion() {
  void run('生成结论', () => penaltyApi.createConclusion({ ...conclusionForm }))
}

function doEstimate(id: number) {
  const draft = estimateDraft[id]
  void run('金额估算', () =>
    penaltyApi.estimate(id, {
      采用天数: draft.days,
      起算依据: draft.basis || '有疑义的起始日（补件前暂估）',
      原文位置: draft.basis,
      保留疑义起始日: true,
    }),
  )
}

function doCheck(id: number) {
  void run('核对预计金额', () => penaltyApi.check(id, {}))
}

function doSign(id: number) {
  void run('签核确认', () => penaltyApi.sign(id))
}

function doHold(id: number) {
  void run('暂缓签核', () => penaltyApi.hold(id, {}))
}

function doResume(id: number) {
  void run('恢复待签', () => penaltyApi.resume(id))
}

function doSupplement(id: number) {
  const draft = supplementDraft[id]
  void run('补件重试', () =>
    penaltyApi.supplement(id, {
      采用天数: draft.days,
      起算依据: draft.basis,
      原文位置: draft.originalRef,
    }),
  )
}

async function doTrace(id: number) {
  try {
    const result = await penaltyApi.trace(id)
    if (result.ok && result.detail) {
      traces[id] = result.detail
      notify(true, `已回查 ${result.detail.解释版本.length} 个解释版本与原文位置`)
    } else {
      notify(false, result.message)
    }
  } catch (error) {
    notify(false, error instanceof Error ? error.message : '回查失败')
  }
}

async function querySettled() {
  try {
    const result = await penaltyApi.settled(settledQuery.clause, settledQuery.subject || undefined)
    settledItems.value = result.items
    queried.value = true
  } catch (error) {
    notify(false, error instanceof Error ? error.message : '结算查询失败')
  }
}

onMounted(reload)
</script>

<style scoped>
.panel {
  background: var(--card-bg, #fff);
  border: 1px solid var(--border-color, #e3e6ee);
  border-radius: 10px;
  padding: 16px;
  margin-bottom: 20px;
}

.inline-form {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 12px;
}

.inline-form input,
.inline-form select {
  min-width: 140px;
  padding: 6px 10px;
}

.wide-cell {
  max-width: 260px;
  white-space: normal;
  word-break: break-all;
}

.conclusion-card {
  border: 1px solid var(--border-color, #e3e6ee);
  border-radius: 10px;
  padding: 14px;
  margin-top: 14px;
}

.conclusion-card[data-status='已签核'] {
  border-color: #67c28a;
}

.conclusion-card[data-status='暂缓'] {
  border-color: #e0a458;
}

.conclusion-head {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
}

.tag {
  font-size: 12px;
  padding: 2px 8px;
  border-radius: 999px;
  background: #eef1f7;
}

.status-tag {
  background: #e7f0ff;
}

.warn-tag {
  background: #fff2e0;
  color: #b26a16;
}

.action-grid {
  display: grid;
  gap: 10px;
  margin: 10px 0;
}

.btn-row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.btn.warn {
  background: #fff2e0;
  border-color: #e0a458;
}

.link.danger {
  color: #c0504d;
}

.version-table {
  margin-top: 8px;
}

.snapshot-box {
  margin-top: 10px;
  padding: 10px;
  border-radius: 8px;
  background: #f4f8f5;
  font-size: 13px;
}

.settled-list {
  margin: 10px 0 0;
  padding-left: 18px;
}

.muted {
  color: #6b7280;
  font-size: 13px;
}

.ok-text {
  color: #2e7d4f;
}
</style>
