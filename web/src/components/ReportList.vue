<script setup>
import { onMounted, ref } from 'vue'
import { api } from '../api'

const props = defineProps({
  code: { type: String, required: true },
})

const files = ref([])
const dir = ref('')
const loading = ref(true)
const error = ref('')

onMounted(async () => {
  const { status, body } = await api.reports(props.code)
  loading.value = false
  if (status !== 200) {
    error.value = '年报清单获取失败'
    return
  }
  files.value = body.files || []
  dir.value = body.dir || ''
})

function sizeText(n) {
  if (!n) return '—'
  return `${(n / 1024 / 1024).toFixed(2)} MB`
}
</script>

<template>
  <div>
    <p v-if="loading" class="status-line">加载中…</p>
    <p v-else-if="error" class="error">{{ error }}</p>
    <p v-else-if="!files.length" class="status-line">
      本地 {{ dir || 'data/reports' }} 下没有 PDF。先用
      <code>python tools/stock_reports/fetch_reports.py &lt;代码&gt; --years N</code> 下载。
    </p>
    <ul v-else class="list">
      <li v-for="f in files" :key="f.name">
        <a :href="`/api/stocks/${code}/reports/${encodeURIComponent(f.name)}`" target="_blank" rel="noopener">
          {{ f.name }}
        </a>
        <span class="num-muted">{{ sizeText(f.size) }} · {{ f.modified?.replace('T', ' ') }}</span>
      </li>
    </ul>
  </div>
</template>
