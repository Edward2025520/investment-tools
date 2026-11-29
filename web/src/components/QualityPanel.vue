<script setup>
import { reactive, watch } from 'vue'

const props = defineProps({
  quality: { type: Object, default: null },
  intrinsic: { type: Object, default: null },
})
const emit = defineEmits(['recalc'])

const form = reactive({ wacc: 0.1, growth: 0.03, terminal_g: 0.02, years: 10 })

watch(
  () => props.intrinsic,
  (v) => {
    if (v?.assumptions) {
      const a = v.assumptions
      form.wacc = a.wacc ?? form.wacc
      form.growth = a.growth ?? form.growth
      form.terminal_g = a.terminal_g ?? form.terminal_g
      form.years = a.years ?? form.years
    }
  },
  { immediate: true },
)

const COLS = ['归母净利', '扣非净利', '扣非差', 'OCF', '资本开支', 'FCF(经营近似)', '折旧摊销', 'ΔWC经营']

function submit() {
  emit('recalc', {
    wacc: Number(form.wacc),
    growth: Number(form.growth),
    terminal_g: Number(form.terminal_g),
    years: Number(form.years),
  })
}
</script>

<template>
  <div v-if="quality">
    <table>
      <thead>
        <tr>
          <th>年份</th>
          <th v-for="c in COLS" :key="c">{{ c }}</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in quality.rows" :key="row['年份']">
          <td>{{ row['年份'] }}</td>
          <td v-for="c in COLS" :key="c">{{ row[c] ?? '—' }}</td>
        </tr>
      </tbody>
    </table>
    <p class="note">
      现金含量（ΣOCF / Σ归母净利，跨 {{ quality.n }} 年）：
      <b>{{ quality.cash_content ?? '无意义（累计利润为负或数据不全）' }}</b>
      · 单位亿元；扣非差 = 归母净利 − 扣非净利；FCF 为经营近似（OCF − 资本开支）。
    </p>

    <h2 style="margin-top: 18px">DCF 每股权益（两阶段现金流折现）</h2>
    <template v-if="intrinsic?.ok">
      <div class="grid-2">
        <div>
          <div class="big">¥{{ intrinsic.per_share }}</div>
          <div class="num-muted">
            现价 {{ intrinsic.price ?? '—' }} · 敏感性区间 {{ intrinsic.grid_lo }} ~ {{ intrinsic.grid_hi }} 元
          </div>
          <div class="num-muted">
            FCF0 = {{ intrinsic.fcf0 }} 亿（{{ intrinsic.base_year }} 年）· 股本 {{ intrinsic.shares }} 亿股 ·
            净债务 {{ intrinsic.net_debt ?? '—' }} 亿 · 每股净资产 {{ intrinsic.bvps ?? '—' }}
          </div>
        </div>
        <div class="field-row">
          <label>WACC<input v-model.number="form.wacc" type="number" step="0.01" /></label>
          <label>显性增速<input v-model.number="form.growth" type="number" step="0.01" /></label>
          <label>永续增速<input v-model.number="form.terminal_g" type="number" step="0.01" /></label>
          <label>显性年数<input v-model.number="form.years" type="number" step="1" /></label>
          <button class="btn" @click="submit">重新计算</button>
        </div>
      </div>

      <p v-for="(n, i) in intrinsic.notes" :key="i" class="note">{{ n }}</p>

      <table>
        <thead>
          <tr>
            <th>WACC \ 永续</th>
            <th v-for="tg in intrinsic.axis_tg" :key="tg">{{ (tg * 100).toFixed(0) }}%</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="(row, i) in intrinsic.grid" :key="i">
            <td>{{ (intrinsic.axis_w[i] * 100).toFixed(0) }}%</td>
            <td v-for="(v, j) in row" :key="j">{{ v ?? '—' }}</td>
          </tr>
        </tbody>
      </table>
      <p class="note">
        默认假设 WACC 10% / 显性增速 3% / 永续 2%，仅演示折现逻辑，不是估值结论。
      </p>
    </template>
    <p v-else-if="intrinsic" class="error">DCF 不可计算：{{ intrinsic.reason }}</p>
    <p v-else class="status-line">DCF 数据加载中…</p>
  </div>
</template>
