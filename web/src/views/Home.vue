<script setup>
import { onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { api } from '../api'

const router = useRouter()
const query = ref('')
const items = ref([])
const recent = ref([])
const loading = ref(false)
const error = ref('')

let timer = null

async function doSearch() {
  const q = query.value.trim()
  if (!q) {
    items.value = []
    return
  }
  loading.value = true
  error.value = ''
  const { status, body } = await api.lookup(q)
  loading.value = false
  if (status !== 200) {
    error.value = '查询失败'
    return
  }
  items.value = body.items || []
}

watch(query, () => {
  clearTimeout(timer)
  timer = setTimeout(doSearch, 250)
})

async function loadRecent() {
  const { status, body } = await api.recent()
  if (status === 200) recent.value = body.items || []
}

function open(code) {
  router.push(`/stock/${code}`)
}

onMounted(loadRecent)
</script>

<template>
  <main class="page">
    <section class="card">
      <h2>查股票</h2>
      <div class="search-box">
        <input v-model="query" placeholder="输入 6 位代码或公司简称，例如 600519 / 茅台" />
      </div>
      <p v-if="loading" class="status-line">查询中…</p>
      <p v-if="error" class="error">{{ error }}</p>
      <ul v-if="items.length" class="list">
        <li v-for="it in items" :key="it.code">
          <span>
            <a href="#" @click.prevent="open(it.code)">{{ it.code }} {{ it.name }}</a>
            <span class="num-muted"> · {{ it.sw1 || '' }} {{ it.sw2 || '' }}</span>
          </span>
          <button class="link" @click="open(it.code)">打开</button>
        </li>
      </ul>
      <p v-else-if="query && !loading && !error" class="status-line">没有匹配结果</p>
    </section>

    <section class="card">
      <h2>最近查看</h2>
      <ul v-if="recent.length" class="list">
        <li v-for="it in recent" :key="it.code">
          <a :href="`/stock/${it.code}`" @click.prevent="open(it.code)">{{ it.code }} {{ it.name }}</a>
          <span class="num-muted">{{ it.last_viewed_at?.replace('T', ' ') }}</span>
        </li>
      </ul>
      <p v-else class="status-line">还没有查看记录</p>
    </section>

    <p class="note">
      首次打开某只股票会触发采集（约 30 秒至数分钟），之后按 30 天 TTL 复用本地快照。
      页面上每个数字都标明来源与口径，不同工具的同名指标可能不一致。
    </p>
  </main>
</template>
