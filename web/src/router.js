import { createRouter, createWebHistory } from 'vue-router'
import Home from './views/Home.vue'
import StockDetail from './views/StockDetail.vue'

export default createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'home', component: Home },
    { path: '/stock/:code', name: 'stock', component: StockDetail },
  ],
})
