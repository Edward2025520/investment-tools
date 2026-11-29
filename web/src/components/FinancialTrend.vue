<script setup>
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import * as echarts from 'echarts'

const props = defineProps({
  data: { type: Object, required: true },
})

const el = ref(null)
let chart = null

const MONEY_KEYS = ['revenue', 'net_profit_parent', 'ocf', 'assets']

function render() {
  if (!el.value || !props.data) return
  if (!chart) chart = echarts.init(el.value)
  const years = props.data.years || []
  const metrics = props.data.metrics || []
  const byKey = Object.fromEntries(metrics.map((m) => [m.key, m]))
  const money = MONEY_KEYS.filter((k) => byKey[k])
  const ratios = metrics.filter((m) => m.unit === '%')

  chart.setOption(
    {
      tooltip: { trigger: 'axis' },
      legend: { bottom: 0, textStyle: { fontSize: 11 } },
      grid: { left: 56, right: 56, top: 24, bottom: 56 },
      xAxis: { type: 'category', data: years },
      yAxis: [
        { type: 'value', name: '亿元', scale: true },
        { type: 'value', name: '%', scale: true, splitLine: { show: false } },
      ],
      series: [
        ...money.map((k) => ({
          name: byKey[k].label,
          type: 'bar',
          data: byKey[k].values,
          barMaxWidth: 22,
        })),
        ...ratios.map((m) => ({
          name: `${m.label}(%)`,
          type: 'line',
          yAxisIndex: 1,
          data: m.values,
          symbolSize: 5,
          connectNulls: true,
        })),
      ],
    },
    true,
  )
}

function resize() {
  chart?.resize()
}

onMounted(() => {
  render()
  window.addEventListener('resize', resize)
})

watch(() => props.data, render, { deep: true })

onBeforeUnmount(() => {
  window.removeEventListener('resize', resize)
  chart?.dispose()
  chart = null
})
</script>

<template>
  <div>
    <div ref="el" class="chart"></div>
    <p class="note">
      金额单位亿元（左轴），比率单位 %（右轴）。归母净利润取利润表口径，与 F-Score 的“净利润”口径不同。
    </p>
    <table>
      <thead>
        <tr>
          <th>年份</th>
          <th v-for="m in data.metrics || []" :key="m.key">{{ m.label }}</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="(year, i) in data.years || []" :key="year">
          <td>{{ year }}</td>
          <td v-for="m in data.metrics || []" :key="m.key">
            {{ m.values?.[i] ?? '—' }}
          </td>
        </tr>
      </tbody>
    </table>
  </div>
</template>
