<script setup>
import MetaBadge from './MetaBadge.vue'

defineProps({
  overview: { type: Object, default: null },
  code: { type: String, required: true },
})
</script>

<template>
  <section class="card">
    <template v-if="overview">
      <h2>
        <span>{{ overview.code }} {{ overview.name || '—' }}</span>
        <span class="tag">{{ overview.market === 'a' ? 'A 股' : overview.market.toUpperCase() }}</span>
        <MetaBadge :meta="overview.meta" />
      </h2>
      <div class="grid-2">
        <div>
          <div v-if="overview.quote" class="big">¥{{ overview.quote.price }}</div>
          <div v-else class="status-line">行情不可用（非 A 股或接口异常）</div>
          <div v-if="overview.quote" class="num-muted">
            PE(静态) {{ overview.quote.pe_ttm ?? '—' }} · PB {{ overview.quote.pb ?? '—' }} ·
            总市值 {{ overview.quote.market_cap_亿 ?? '—' }} 亿
          </div>
        </div>
        <div>
          <div class="num-muted">
            行业：{{ overview.industry?.sw1 || '—' }} / {{ overview.industry?.sw2 || '—' }} /
            {{ overview.industry?.sw3 || '—' }}
          </div>
          <div class="num-muted">本地年报 PDF：{{ overview.reports_count }} 份</div>
        </div>
      </div>
    </template>
    <template v-else>
      <h2>{{ code }}</h2>
      <p class="status-line">加载中…</p>
    </template>
  </section>
</template>
