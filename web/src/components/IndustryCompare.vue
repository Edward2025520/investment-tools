<script setup>
const props = defineProps({
  industry: { type: Object, default: null },
  relative: { type: Object, default: null },
})

function fmt(v) {
  return v === null || v === undefined ? '—' : v
}

function dupontRow(label, d) {
  if (!d) return { label, net: '—', turnover: '—', multiplier: '—' }
  return {
    label,
    net: d.net_margin !== undefined ? `${(d.net_margin * 100).toFixed(2)}%` : '—',
    turnover: d.asset_turnover?.toFixed?.(2) ?? '—',
    multiplier: d.equity_multiplier?.toFixed?.(2) ?? '—',
  }
}

function relLine(name, block) {
  const d = block?.describe
  if (!d) return '无有效样本'
  return `中位 ${fmt(d.median)} · P25 ${fmt(d.p25)} · P75 ${fmt(d.p75)} · n=${d.n}`
}
</script>

<template>
  <div>
    <template v-if="industry">
      <p class="num-muted">
        行业粒度：申万{{ industry.industry?.level }}级
        （{{ industry.industry?.sw1 }} / {{ industry.industry?.sw2 }}）·
        样本 {{ industry.peers }} 只
        <span v-if="industry.industry?.truncated">（已截断）</span>
      </p>
      <table>
        <thead>
          <tr>
            <th>指标</th>
            <th>本公司</th>
            <th>行业中位</th>
            <th>市值加权</th>
            <th>截尾均值</th>
            <th>排名</th>
            <th>分位</th>
            <th>n</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="m in industry.metrics" :key="m.key">
            <td>{{ m.label }}</td>
            <td>{{ fmt(m.target) }}</td>
            <td>{{ fmt(m.median) }}</td>
            <td>{{ fmt(m.weighted) }}</td>
            <td>{{ fmt(m.trimmed) }}</td>
            <td>{{ fmt(m.rank) }}</td>
            <td>{{ fmt(m.pct) }}%</td>
            <td>{{ m.n }}</td>
          </tr>
        </tbody>
      </table>
      <p class="note">
        主看「行业中位」（对亏损/极值稳健）；简单均值易被极值拖偏，市值加权代表行业整体。
        排名 1 = 行业第一，分位越小越靠前。
      </p>

      <table v-if="industry.dupont" style="margin-top: 12px">
        <thead>
          <tr>
            <th>杜邦分解</th>
            <th>净利率</th>
            <th>资产周转</th>
            <th>权益乘数</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in [dupontRow('本公司', industry.dupont.company), dupontRow('行业典型', industry.dupont.industry)]" :key="row.label">
            <td>{{ row.label }}</td>
            <td>{{ row.net }}</td>
            <td>{{ row.turnover }}</td>
            <td>{{ row.multiplier }}</td>
          </tr>
        </tbody>
      </table>
    </template>

    <template v-if="relative">
      <h2 style="margin-top: 18px">同行估值分位（PE / PB）</h2>
      <div class="grid-2">
        <div>
          <div><b>PE(静态)</b>：{{ fmt(relative.target?.pe_ttm) }}，分位 {{ fmt(relative.pe?.pct) }}%</div>
          <div class="num-muted">{{ relLine('pe', relative.pe) }}</div>
        </div>
        <div>
          <div><b>PB</b>：{{ fmt(relative.target?.pb) }}，分位 {{ fmt(relative.pb?.pct) }}%</div>
          <div class="num-muted">{{ relLine('pb', relative.pb) }}</div>
        </div>
      </div>
      <table style="margin-top: 12px">
        <thead>
          <tr>
            <th>代码</th>
            <th>名称</th>
            <th>PE</th>
            <th>PB</th>
            <th>市值(亿)</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="p in (relative.peers || []).slice(0, 12)" :key="p.code">
            <td>{{ p.code }}</td>
            <td>{{ p.name }}</td>
            <td>{{ fmt(p.pe_ttm) }}</td>
            <td>{{ fmt(p.pb) }}</td>
            <td>{{ fmt(p['market_cap_亿']) }}</td>
          </tr>
        </tbody>
      </table>
      <p class="note">只做描述性分位，不评分、不推荐；PE 为静态口径，亏损股无 PE。</p>
    </template>
  </div>
</template>
