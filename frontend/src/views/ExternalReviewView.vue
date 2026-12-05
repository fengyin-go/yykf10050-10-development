<template>
  <section class="page" data-module="external_review">
    <header class="page-head">
      <div>
        <h2>外部复核委派</h2>
        <p class="page-desc">
          委派与签字同时绑定合同、片段版本、复核员与目标评估；外部复核员只能阅览受托片段并对受托评估签字，
          资格按签字实际生效与撤权顺序判断，回收前已生效签字仅可用于绑定的原评估。
        </p>
      </div>
    </header>

    <p v-if="message" class="status-legend" :data-ok="lastOk" role="status">{{ message }}</p>

    <!-- ===================== 内部人员区 ===================== -->
    <article class="stat-card" style="margin-bottom: 24px">
      <h3>内部人员：登记 / 回收 / 核验确认</h3>

      <form class="filter-bar" @submit.prevent="submitDelegation">
        <label v-for="field in delegationFields" :key="field" class="filter-item">
          <span>{{ field }}</span>
          <input v-model="delegationForm[field]" :data-testid="`dlg-${field}`" required />
        </label>
        <button class="btn primary" data-testid="submit-delegation" type="submit">登记委派</button>
      </form>

      <div class="table-scroll">
        <table class="data-table">
          <thead>
            <tr>
              <th>委派编号</th><th>合同/片段/版本</th><th>外部复核员</th><th>目标评估</th>
              <th>状态</th><th>生效签字</th><th>撤权/采用</th><th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in internalRows" :key="String(row.id)" :data-status="String(row.status)">
              <td>{{ row.委派编号 }}</td>
              <td>{{ row.合同编号 }} / {{ row.片段编号 }} / {{ row.片段版本 }}</td>
              <td>{{ row.外部复核员 }}</td>
              <td>{{ row.目标评估编号 }}</td>
              <td>{{ row.status }}</td>
              <td>{{ row.签字编号 ?? '—' }}<small v-if="row.签字生效序号 != null">（序号 {{ row.签字生效序号 }}）</small></td>
              <td>
                撤权 {{ row.撤权序号 ?? '—' }} ｜ 采用 {{ row.采用评估编号 ?? '未采用' }}
              </td>
              <td class="row-actions">
                <button class="link" type="button" data-testid="revoke" @click="doRevoke(row.id)">回收委派</button>
                <button class="link" type="button" data-testid="confirm" @click="doConfirm(row)">
                  核验并确认原评估
                </button>
              </td>
            </tr>
            <tr v-if="!internalRows.length">
              <td colspan="8" class="empty-state">暂无委派，先在上方登记一条。</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p class="page-foot" style="margin-top: 8px">
        确认编号自动生成（CONF-时间戳），重复确认只接回同一份合法签字，不会重复采用。
      </p>
    </article>

    <!-- ===================== 外部复核员区 ===================== -->
    <article class="stat-card">
      <h3>外部复核员：受托片段阅览 / 签字 / 交接</h3>
      <form class="filter-bar" @submit.prevent="loadScope">
        <label class="filter-item">
          <span>复核员标识</span>
          <input v-model="reviewer" data-testid="reviewer" required placeholder="例如 外部复核员E" />
        </label>
        <button class="btn primary" data-testid="load-scope" type="submit">打开我的受托页面</button>
      </form>

      <div class="table-scroll">
        <table class="data-table">
          <thead>
            <tr>
              <th>委派编号</th><th>可读片段</th><th>版本</th><th>目标评估</th><th>风险意见</th>
              <th>签字</th><th>交接</th><th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in scopeRows" :key="String(row.id)">
              <td>{{ row.委派编号 }}</td>
              <td>{{ row.合同编号 }} / {{ row.片段编号 }}</td>
              <td>{{ row.片段版本 }}</td>
              <td>{{ row.目标评估编号 }}</td>
              <td>{{ row.风险意见 }}</td>
              <td>{{ row.签字编号 ?? '未签' }}</td>
              <td>{{ row.交接时间 != null ? '已交回' : '未交回' }}</td>
              <td class="row-actions">
                <button class="link" type="button" data-testid="sign" @click="doSign(row)">
                  按受托意见签字
                </button>
                <button class="link" type="button" data-testid="handover" @click="doHandover(row)">
                  交回签字
                </button>
                <button class="link" type="button" data-testid="stale-read" @click="doStaleRead(row.id)">
                  模拟旧页面查看
                </button>
              </td>
            </tr>
            <tr v-if="!scopeRows.length">
              <td colspan="8" class="empty-state">当前复核员名下没有生效中的受托片段（回收后旧页面也读不到）。</td>
            </tr>
          </tbody>
        </table>
      </div>
    </article>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'

import {
  confirmEvaluation,
  createDelegation,
  externalGet,
  externalHandover,
  externalScope,
  externalSign,
  loadDelegationLedger,
  revokeDelegation,
  type DelegationRow,
  type DelegationValues,
} from '@/api/backend-service'

const delegationFields: (keyof DelegationValues)[] = [
  '合同编号', '片段编号', '片段版本', '外部复核员', '目标评估编号', '风险意见',
]
const emptyForm = (): DelegationValues => ({
  合同编号: 'C7-乙合同',
  片段编号: 'C7',
  片段版本: 'v1',
  外部复核员: '外部复核员E',
  目标评估编号: 'RISK-YI-C7-V1',
  风险意见: '中风险-条款表述模糊需人工确认',
})

const delegationForm = ref<DelegationValues>(emptyForm())
const internalRows = ref<DelegationRow[]>([])
const scopeRows = ref<DelegationRow[]>([])
const reviewer = ref('外部复核员E')
const message = ref('')
const lastOk = ref(true)

function notify(ok: boolean, text: string) {
  lastOk.value = ok
  message.value = text
}

async function loadLedger() {
  try {
    internalRows.value = await loadDelegationLedger()
  } catch (error) {
    notify(false, error instanceof Error ? error.message : '内部台账读取失败')
  }
}

async function submitDelegation() {
  const result = await createDelegation({ ...delegationForm.value })
  notify(result.ok, result.message)
  if (result.ok) {
    await loadLedger()
    await loadScope()
  }
}

async function doRevoke(id: number) {
  const result = await revokeDelegation(id)
  notify(result.ok, result.message)
  await loadLedger()
  await loadScope()
}

async function doConfirm(row: DelegationRow) {
  const confirmNo = `CONF-${Date.now()}`
  const result = await confirmEvaluation(row.id, row.目标评估编号, confirmNo)
  notify(result.ok, result.message)
  await loadLedger()
}

async function loadScope() {
  try {
    const payload = await externalScope(reviewer.value.trim())
    scopeRows.value = payload.items
    notify(payload.ok, `受托片段 ${payload.items.length} 条，读取范围仅限本人受托项`)
  } catch (error) {
    notify(false, error instanceof Error ? error.message : '受托页面读取失败')
  }
}

async function doSign(row: DelegationRow) {
  // 每次签字生成唯一请求号；同一请求号重放会接回同一份凭据而不是重复签。
  const requestNo = `REQ-${Date.now()}`
  const result = await externalSign(
    row.id,
    reviewer.value.trim(),
    row.风险意见,
    requestNo,
    {
      合同编号: row.合同编号,
      片段编号: row.片段编号,
      片段版本: row.片段版本,
      目标评估编号: row.目标评估编号,
    },
  )
  notify(result.ok, result.message)
  await loadLedger()
  await loadScope()
}

async function doHandover(row: DelegationRow) {
  const result = await externalHandover(row.id, reviewer.value.trim(), `PKT-${Date.now()}`)
  notify(result.ok, result.message)
  await loadLedger()
}

async function doStaleRead(id: number) {
  // 回收后外部复核员持旧页面查看：后端按本人+生效中校验，应当失败且不泄露记录。
  const result = await externalGet(id, reviewer.value.trim())
  notify(result.ok, result.ok ? '旧页面仍可读取（委派仍生效）' : `旧页面访问被拒绝：${result.message}`)
}

onMounted(() => {
  void loadLedger()
  void loadScope()
})
</script>
