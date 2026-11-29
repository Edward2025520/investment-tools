<script setup>
import { onMounted, reactive, ref } from 'vue'
import { useRoute } from 'vue-router'
import { api, pollTask } from '../api'
import PriceHeader from '../components/PriceHeader.vue'
import FinancialTrend from '../components/FinancialTrend.vue'
import QualityPanel from '../components/QualityPanel.vue'
import FScorePanel from '../components/FScorePanel.vue'
import IndustryCompare from '../components/IndustryCompare.vue'
import BasicInfo from '../components/BasicInfo.vue'

const route = useRoute()
const code = route.params.code
const overview = ref(null)
const state = reactive({})

const KINDS = ['financial', 'quality', 'fscore', 'industry', 'relative', 'intrinsic']
const TITLES = {
  financial: '财务趋势',
  quality: '盈利质量',
  fscore: 'F-Score',
  industry: '同行对比',
  relative: '估值分位',
  intrinsic: 'DCF 每股权益',
}

function kinds() {
  return overview.value?.supported_kinds || KINDS
}

function slot(kind) {
  if (!state[kind]) state[kind] = { status: 'idle', data: null, meta: null, steps: [], error: '' }
  return state[kind]
}

async function loadOverview() {
  const { status, body } = await api.overview(code)
  if (status === 200) overview.value = body
}

async function load(kind) {
  const s = slot(kind)
  s.status = 'loading'
  s.error = ''
  const { status, body } = await api.module(code, kind)
  if (status === 202) {
    s.status = 'collecting'
    s.taskId = body.task_id
    try {
      await pollTask(body.task_id, (t) => {
        s.steps = t.steps || []
      })
      return load(kind)
    } catch (e) {
      s.status = 'error'
      s.error = e.message || String(e)
      return
    }
  }
  if (status !== 200) {
    s.status = 'error'
    const detail = body?.detail
    s.error = detail?.message || (typeof detail === 'string' ? detail : JSON.stringify(detail || body))
    return
  }
  s.data = body
  s.meta = body.meta
  s.status = 'ready'
}

async function refresh(kind) {
  const s = slot(kind)
  s.status = 'collecting'
  await api.refresh(code, [kind])
  await load(kind)
}

async function recalc(params) {
  const s = slot('intrinsic')
  const { status, body } = await api.calcIntrinsic(code, params)
  if (status === 200) {
    s.data = body
    s.meta = body.meta
    s.status = 'ready'
  } else {
    s.error = body?.detail || '重算失败'
  }
}

onMounted(async () => {
  await loadOverview()
  for (const kind of kinds()) load(kind)
})
</script>

<template>
  <main class="page">
    <PriceHeader :overview="overview" :code="code" />

    <section v-for="kind in kinds()" :key="kind" class="card">
      <h2>
        {{ TITLES[kind] }}
        <span v-if="slot(kind).meta" class="meta">
          <span :class="['dot', slot(kind).meta.stale ? 'warn' : 'ok']"></span>
          {{ slot(kind).meta.source }}
          <span v-if="slot(kind).meta.fetched_at">· {{ slot(kind).meta.fetched_at.replace('T', ' ') }}</span>
          <button class="link" @click="refresh(kind)">刷新</button>
        </span>
      </h2>

      <p v-if="slot(kind).status === 'loading'" class="status-line">加载中…</p>

      <div v-else-if="slot(kind).status === 'collecting'" class="status-line">
        首次采集进行中（约 30 秒至 5 分钟），完成后自动显示。
        <span v-if="slot(kind).steps?.length">
          已完成：{{ slot(kind).steps.map((s) => s.kind).join('、') }}
        </span>
      </div>

      <p v-else-if="slot(kind).status === 'error'" class="error">{{ slot(kind).error }}</p>

      <template v-else-if="slot(kind).status === 'ready'">
        <FinancialTrend v-if="kind === 'financial'" :data="slot(kind).data" />
        <QualityPanel
          v-else-if="kind === 'quality'"
          :quality="slot(kind).data"
          :intrinsic="slot('intrinsic').data"
          @recalc="recalc"
        />
        <FScorePanel v-else-if="kind === 'fscore'" :data="slot(kind).data" />
        <IndustryCompare
          v-else-if="kind === 'industry'"
          :industry="slot(kind).data"
          :relative="slot('relative').data"
        />
        <div v-else-if="kind === 'relative'" class="note">
          估值分位已并入上方「同行对比」，也可单独查看：
          <IndustryCompare :industry="null" :relative="slot(kind).data" />
        </div>
        <div v-else-if="kind === 'intrinsic'" class="note">
          DCF 结果已并入上方「盈利质量」，参数可在那里重算。
          <span v-if="slot(kind).data?.ok === false">当前不可计算：{{ slot(kind).data.reason }}</span>
        </div>
      </template>
    </section>

    <BasicInfo :overview="overview" :code="code" />
  </main>
</template>
