<script setup>
import { computed } from 'vue'

const props = defineProps({
  data: { type: Object, required: true },
})

const comp = computed(() => props.data.composite || null)

const CMP = [
  ['营收', '亿'],
  ['净利润', '亿'],
  ['毛利率', '%'],
  ['ROA', '%'],
  ['现金流', '亿'],
]

function label(i) {
  return props.data.item_labels?.[i] || `第 ${i + 1} 项`
}

function cls(v) {
  if (v === true) return 'pill pass'
  if (v === false) return 'pill fail'
  return 'pill skip'
}

function text(v) {
  if (v === true) return '通过'
  if (v === false) return '未过'
  return '缺数据'
}

function gradeClass(g) {
  const m = { A: 'a', B: 'b', C: 'c', D: 'd' }
  return `grade ${m[g] || 'd'}`
}

function compositeReason() {
  if (!comp.value) return '无综合评分'
  return comp.value.error || comp.value.grade || '数据不足'
}
</script>

<template>
  <div>
    <p v-if="data.applicable === false" class="note">
      金融类不适用：{{ data.reason }}。银行/保险/券商的现金流与负债口径与工商企业不可比，故不参与打分。
    </p>

    <template v-if="data.applicable !== false">
      <div v-if="comp && comp.total != null" class="composite-head">
        <div class="composite-score">
          {{ comp.total }}<span class="num-muted">/100</span>
        </div>
        <div>
          <span :class="gradeClass(comp.grade)">{{ comp.grade }}</span>
          <div class="num-muted" style="font-size: 12px; margin-top: 4px">
            多维综合分：5 维加权，估值不计分
          </div>
        </div>
      </div>
      <p v-else-if="data.composite" class="note">综合分不可用（{{ compositeReason() }}）</p>

      <div v-if="comp?.dims?.length" class="dim-list">
        <div v-for="d in comp.dims" :key="d.key" class="dim-row">
          <span class="dim-name">{{ d.label }}</span>
          <span class="dim-track">
            <span class="dim-fill" :style="{ width: `${d.score ?? 0}%` }"></span>
          </span>
          <span class="dim-score">{{ d.score ?? '—' }}</span>
        </div>
        <p class="note">
          权重 {{ comp.dims.map((d) => `${d.label} ${Math.round(d.weight * 100)}%`).join(' · ') }}；
          缺失指标的维度按其余可用维度重归一。
          <template v-if="comp.peer?.available">
            行业分位参照 {{ comp.peer.industry?.sw2 || comp.peer.industry?.sw1 }}（{{
              comp.peer.industry?.used || 0
            }}
            家）。
          </template>
          <template v-else-if="comp.peer?.reason">
            无行业分位：{{ comp.peer.reason }}。
          </template>
        </p>
        <p v-if="comp.peer?.quotes?.available" class="note">
          估值（不计分）：PE {{ comp.peer.quotes.pe }}（同行中位 {{ comp.peer.quotes.pe_median }}），
          PB {{ comp.peer.quotes.pb }}（同行中位 {{ comp.peer.quotes.pb_median }}）。
        </p>
      </div>

      <div class="big" style="margin-top: 18px">
        {{ data.total ?? '—' }} / {{ data.applied ?? '—' }}
        <span class="num-muted" style="font-size: 13px">适用项得分（旧 F-Score）</span>
      </div>
      <p class="note">
        基于 {{ data.years }} 个年报期的 Piotroski F-Score（9 项），保留旧口径供对照。
      </p>

      <table>
        <thead>
          <tr>
            <th>#</th>
            <th>检查项</th>
            <th>结果</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="(v, i) in data.items" :key="i">
            <td>{{ i + 1 }}</td>
            <td>{{ label(i) }}</td>
            <td><span :class="cls(v)">{{ text(v) }}</span></td>
          </tr>
        </tbody>
      </table>

      <table style="margin-top: 14px">
        <thead>
          <tr>
            <th>同比指标</th>
            <th>今年</th>
            <th>去年</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="[key, unit] in CMP" :key="key">
            <td>{{ key }}（{{ unit }}）</td>
            <td>{{ data.cmp?.[key]?.[0] ?? '—' }}</td>
            <td>{{ data.cmp?.[key]?.[1] ?? '—' }}</td>
          </tr>
        </tbody>
      </table>
    </template>
  </div>
</template>
