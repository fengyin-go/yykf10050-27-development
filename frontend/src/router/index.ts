import { createRouter, createWebHistory } from 'vue-router'

import Overview from '@/views/Overview.vue'
import PenaltyWorkbench from '@/views/PenaltyWorkbench.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    { path: '/penalty-workflow', name: 'penalty-workflow', component: PenaltyWorkbench },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router
