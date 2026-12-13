<script setup>
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { api, errorMessage } from './api.js'
import BaselinePanel from './components/BaselinePanel.vue'

const loginUrl = '/api-auth/login/?next=/'
const types = {
  ADDITION: '新增功能',
  MODIFICATION: '修改既有需求',
  CLARIFICATION: '釐清原有需求',
}
const statuses = { PENDING: '待決策', ACCEPTED: '已接受', REJECTED: '已拒絕' }
const number = new Intl.NumberFormat('zh-TW')
const date = new Intl.DateTimeFormat('zh-TW', {
  dateStyle: 'medium',
  timeStyle: 'short',
  timeZone: 'Asia/Taipei',
})

const projectLink = id => '#/projects/' + id
const currentId = () => location.hash.match(/^#\/projects\/0*(\d+)$/)?.[1] ?? null
const money = value => 'NT$' + number.format(value)
const projectId = ref(currentId())
const projects = ref([])
const detail = ref(null)
const screen = ref('loading')
const authenticated = ref(false)
const signingOut = ref(false)
const logoutError = ref('')
const loginLink = ref(null)
const screenError = ref('')
const actionError = ref('')
const showLoginLink = ref(false)
const notice = ref('')
const heading = ref(null)
const projectName = ref(null)
const changeTitle = ref(null)
const projectForm = ref(null)
const changeForm = ref(null)
const savingProject = ref(false)
const savingChange = ref(false)
const savingBaseline = ref(false)
const deciding = ref(null)
const removingChange = ref(null)
const changeActionBusy = computed(() => savingChange.value || deciding.value !== null || removingChange.value !== null)
const needsBaseline = computed(() => changeForm.value?.change_type !== 'ADDITION')
const clarification = computed(() => changeForm.value?.change_type === 'CLARIFICATION')

let activeLoad
let baselineKey = 0

function baselineField() {
  return { key: ++baselineKey, title: '', description: '' }
}

function syncRoute() {
  projectId.value = currentId()
}

function isSignedOut(error) {
  return error.status === 401 || error.code === 'not_authenticated'
}

function clearPrivateState() {
  activeLoad?.abort()
  authenticated.value = false
  projects.value = []
  detail.value = null
  projectForm.value = null
  changeForm.value = null
  screenError.value = ''
  actionError.value = ''
  showLoginLink.value = false
  logoutError.value = ''
  notice.value = ''
}

function showSignedOut() {
  clearPrivateState()
  screen.value = 'signed-out'
}

async function signOut() {
  if (signingOut.value) return
  signingOut.value = true
  logoutError.value = ''
  try {
    await api.logout()
    showSignedOut()
  } catch (error) {
    if (isSignedOut(error)) showSignedOut()
    else if (authenticated.value) logoutError.value = errorMessage(error, '無法登出，請重試。')
  } finally {
    signingOut.value = false
  }
  if (screen.value === 'signed-out') {
    await nextTick()
    loginLink.value?.focus()
  }
}

function report(error, output, fallback) {
  if (isSignedOut(error)) {
    showSignedOut()
    return
  }
  if (output === actionError) showLoginLink.value = error.status === 403
  output.value = errorMessage(error, fallback)
}

async function loadRoute() {
  activeLoad?.abort()
  activeLoad = new AbortController()
  const { signal } = activeLoad
  const id = projectId.value
  screen.value = 'loading'
  screenError.value = ''

  try {
    if (id) {
      const [project, changes, summary] = await Promise.all([
        api.project(id, signal),
        api.changes(id, signal),
        api.summary(id, signal),
      ])
      if (signal.aborted) return
      detail.value = { project, changes, summary }
    } else {
      const result = await api.projects(signal)
      if (signal.aborted) return
      projects.value = result
      detail.value = null
    }
    authenticated.value = true
    screen.value = 'ready'
  } catch (error) {
    if (signal.aborted) return
    if (error.code === 'not_found') authenticated.value = true
    screen.value = 'error'
    report(error, screenError, '無法載入資料，請重試。')
  }
}

watch(projectId, async (id, previous) => {
  projectForm.value = null
  changeForm.value = null
  notice.value = ''
  actionError.value = ''
  await loadRoute()
  if (previous !== undefined && projectId.value === id) {
    await nextTick()
    heading.value?.focus()
  }
}, { immediate: true })

function onPageHide(event) {
  if (!event.persisted) return
  clearPrivateState()
  screen.value = 'loading'
}

function onPageShow(event) {
  if (event.persisted) loadRoute()
}

onMounted(() => {
  window.addEventListener('hashchange', syncRoute)
  window.addEventListener('pagehide', onPageHide)
  window.addEventListener('pageshow', onPageShow)
})
onUnmounted(() => {
  activeLoad?.abort()
  window.removeEventListener('hashchange', syncRoute)
  window.removeEventListener('pagehide', onPageHide)
  window.removeEventListener('pageshow', onPageShow)
})

async function openProjectForm() {
  actionError.value = ''
  projectForm.value = { name: '', description: '', hourly_rate: '', baseline: [baselineField()] }
  await nextTick()
  projectName.value?.focus()
}

async function saveProject() {
  if (savingProject.value) return
  const form = projectForm.value
  actionError.value = ''
  savingProject.value = true
  try {
    const created = await api.createProject({
      name: form.name,
      description: form.description,
      hourly_rate: form.hourly_rate,
      scope_items: form.baseline.map(({ title, description }) => ({ title, description })),
    })
    if (projectForm.value === form) location.hash = projectLink(created.id)
  } catch (error) {
    if (projectForm.value === form) report(error, actionError, '無法建立專案，請重試。')
  } finally {
    savingProject.value = false
  }
}

async function openChangeForm(change = null) {
  notice.value = ''
  actionError.value = ''
  changeForm.value = {
    id: change?.id ?? null,
    title: change?.title ?? '',
    description: change?.description ?? '',
    classification_reason: change?.classification_reason ?? '',
    change_type: change?.change_type ?? 'ADDITION',
    scope_item: change?.scope_item ?? '',
    estimated_minutes: change?.estimated_minutes ?? '',
  }
  await nextTick()
  changeTitle.value?.focus()
}

function cancelChangeForm() {
  changeForm.value = null
  actionError.value = ''
}

async function saveChange() {
  if (changeActionBusy.value) return
  const id = projectId.value
  const form = changeForm.value
  actionError.value = ''
  savingChange.value = true
  try {
    const { id: changeId, ...fields } = form
    const payload = {
      ...fields,
      estimated_minutes: clarification.value ? 0 : form.estimated_minutes,
      scope_item: needsBaseline.value ? form.scope_item : null,
    }
    if (changeId) await api.updateChange(changeId, payload)
    else await api.createChange(id, payload)
    if (!authenticated.value || projectId.value !== id) return
    if (changeForm.value === form) changeForm.value = null
    notice.value = changeId ? '已更新變更評估。' : '已儲存變更評估。'
    await loadRoute()
  } catch (error) {
    if (changeForm.value !== form) return
    report(error, actionError, '無法儲存變更，請重試。')
    if (form.id && (error.status === 409 || error.status === 404)) {
      changeForm.value = null
      await loadRoute()
    }
  } finally {
    savingChange.value = false
  }
}

async function removeChange(change) {
  if (changeActionBusy.value || changeForm.value) return
  if (!window.confirm(`永久刪除變更評估「${change.title}」？`)) return

  const id = projectId.value
  removingChange.value = change.id
  notice.value = ''
  actionError.value = ''
  try {
    await api.removeChange(change.id)
    if (!authenticated.value || projectId.value !== id) return
    notice.value = '已刪除變更評估。'
    await loadRoute()
  } catch (error) {
    if (!authenticated.value || projectId.value !== id) return
    report(error, actionError, '無法刪除變更評估，請重試。')
    if (error.status === 409 || error.status === 404) await loadRoute()
  } finally {
    removingChange.value = null
  }
}

async function decide(change, target) {
  if (changeActionBusy.value || changeForm.value?.id === change.id) return
  const id = projectId.value
  deciding.value = change.id
  notice.value = ''
  actionError.value = ''
  try {
    await api.decide(change.id, target)
    if (!authenticated.value || projectId.value !== id) return
    notice.value = target === 'ACCEPTED' ? '已接受變更。' : '已拒絕變更。'
    await loadRoute()
  } catch (error) {
    if (!authenticated.value || projectId.value !== id) return
    report(error, actionError, '無法記錄決策，請重試。')
    if (error.status === 409) await loadRoute()
  } finally {
    deciding.value = null
  }
}

async function writeBaseline(write, success, failure) {
  if (savingBaseline.value) return
  const id = projectId.value
  savingBaseline.value = true
  notice.value = ''
  actionError.value = ''
  try {
    await write(id)
    if (!authenticated.value || projectId.value !== id) return
    notice.value = success
    await loadRoute()
  } catch (error) {
    if (!authenticated.value || projectId.value !== id) return
    report(error, actionError, failure)
    if (error.status === 409 || error.status === 404) await loadRoute()
  } finally {
    savingBaseline.value = false
  }
}

function createBaseline(fields) {
  return writeBaseline(
    project => api.createBaseline(project, fields),
    '已新增原始基準。',
    '無法新增原始基準，請重試。',
  )
}

function updateBaseline(itemId, fields) {
  return writeBaseline(
    project => api.updateBaseline(project, itemId, fields),
    '已更新原始基準。',
    '無法更新原始基準，請重試。',
  )
}

function removeBaseline(itemId) {
  return writeBaseline(
    project => api.removeBaseline(project, itemId),
    '已刪除原始基準。',
    '無法刪除原始基準，請重試。',
  )
}

function baselineTitle(id) {
  return detail.value.project.scope_items.find(item => item.id === id)?.title ?? '—'
}
</script>

<template>
  <header class="site-header">
    <div class="frame">
      <span class="brand"><span class="brand-mark" aria-hidden="true"></span>ScopeGuard</span>
      <div class="header-actions">
        <a class="nav-link" href="/api/docs/">API 文件</a>
        <button v-if="authenticated" class="secondary logout-button" type="button" :disabled="signingOut"
          @click="signOut">{{ signingOut ? '登出中…' : '登出' }}</button>
      </div>
    </div>
  </header>

  <main class="frame">
    <a v-if="projectId && screen !== 'signed-out'" class="back-link" href="#">← 返回專案清單</a>
    <div class="page-head">
      <div>
        <h1 id="page-heading" ref="heading" tabindex="-1">
          {{ projectId ? (screen === 'ready' && detail ? detail.project.name : '專案詳情') : '專案' }}
        </h1>
        <p v-if="projectId && screen === 'ready' && detail?.project.description" class="description">
          {{ detail.project.description }}
        </p>
      </div>
      <button v-if="!projectId && screen === 'ready' && !projectForm" class="action" type="button" @click="openProjectForm">
        新增專案
      </button>
    </div>

    <p v-if="notice && screen !== 'signed-out'" class="notice" role="status">{{ notice }}</p>
    <p v-if="logoutError" class="error detail-error" role="alert">{{ logoutError }}</p>
    <section v-if="screen === 'loading'" class="panel state">
      <p role="status">正在載入{{ projectId ? '專案詳情' : '專案' }}…</p>
    </section>
    <section v-else-if="screen === 'signed-out'" class="panel state">
      <p role="status">請登入後查看或修改你的專案。</p>
      <a ref="loginLink" class="action" :href="loginUrl">登入</a>
    </section>
    <section v-else-if="screen === 'error'" class="panel state">
      <p role="alert">{{ screenError }}</p>
      <button class="action" type="button" @click="loadRoute">重新載入</button>
    </section>

    <template v-else-if="!projectId">
      <section v-if="projectForm" class="panel workspace-panel" aria-labelledby="create-project-heading">
        <h2 id="create-project-heading">建立專案與原始基準</h2>
        <form @submit.prevent="saveProject">
          <fieldset class="form-fields" :disabled="savingProject">
            <div class="fields two-column">
              <label class="field">專案名稱<input ref="projectName" v-model="projectForm.name" maxlength="200" required /></label>
              <label class="field">每小時費率（NT$）<input v-model.number="projectForm.hourly_rate" type="number" min="1" max="1000000" step="1" required /></label>
            </div>
            <label class="field">專案說明<textarea v-model="projectForm.description" rows="2" maxlength="4000"></textarea></label>
            <fieldset v-for="(item, index) in projectForm.baseline" :key="item.key" class="baseline-entry">
              <legend>基準項目 {{ index + 1 }}</legend>
              <div class="fields two-column">
                <label class="field">基準標題 {{ index + 1 }}<input v-model="item.title" maxlength="200" required /></label>
                <label class="field">基準說明 {{ index + 1 }}<textarea v-model="item.description" rows="2" maxlength="4000"></textarea></label>
              </div>
              <button v-if="projectForm.baseline.length > 1" class="secondary" type="button" @click="projectForm.baseline.splice(index, 1)">
                移除基準 {{ index + 1 }}
              </button>
            </fieldset>
            <div class="actions">
              <button class="secondary" type="button" @click="projectForm.baseline.push(baselineField())">新增基準項目</button>
            </div>
            <p v-if="actionError" class="error" role="alert">
              {{ actionError }} <a v-if="showLoginLink" :href="loginUrl">重新登入</a>
            </p>
            <div class="actions">
              <button class="action" type="submit">{{ savingProject ? '建立中…' : '建立專案' }}</button>
              <button class="secondary" type="button" @click="projectForm = null">取消</button>
            </div>
          </fieldset>
        </form>
      </section>

      <section v-if="projects.length" class="panel project-list">
        <table aria-labelledby="page-heading">
          <thead><tr><th scope="col">專案名稱</th><th scope="col" class="rate">每小時費率</th></tr></thead>
          <tbody>
            <tr v-for="project in projects" :key="project.id">
              <th scope="row"><a :href="projectLink(project.id)">{{ project.name }}</a></th>
              <td class="rate">{{ money(project.hourly_rate) }}</td>
            </tr>
          </tbody>
        </table>
      </section>
      <section v-else-if="!projectForm" class="panel state"><p role="status">目前沒有專案。</p></section>
    </template>

    <template v-else-if="detail">
      <section class="summary" aria-labelledby="summary-heading">
        <h2 id="summary-heading">已接受的追加</h2>
        <dl class="summary-values">
          <div><dt>追加費用</dt><dd>{{ money(detail.summary.accepted_additional_fee) }}</dd></div>
          <div><dt>額外工時</dt><dd>{{ number.format(detail.summary.accepted_estimated_minutes) }} 分鐘</dd></div>
        </dl>
      </section>

      <p v-if="actionError" class="error detail-error" role="alert">
        {{ actionError }} <a v-if="showLoginLink" :href="loginUrl">重新登入</a>
      </p>

      <div class="detail-grid">
        <BaselinePanel
          :items="detail.project.scope_items"
          :changes="detail.changes"
          :saving="savingBaseline"
          @create="createBaseline"
          @save="updateBaseline"
          @remove="removeBaseline"
          @editing="actionError = ''"
        />

        <section class="change-workspace" aria-labelledby="change-heading">
          <div class="section-head">
            <h2 id="change-heading">變更評估</h2>
            <button v-if="!changeForm" class="action" type="button" :disabled="changeActionBusy"
              @click="openChangeForm()">評估變更</button>
          </div>
          <form v-if="changeForm" class="panel workspace-panel" @submit.prevent="saveChange">
            <h3 v-if="changeForm.id">編輯變更評估</h3>
            <fieldset class="form-fields" :disabled="changeActionBusy">
              <label class="field">變更標題<input ref="changeTitle" v-model="changeForm.title" maxlength="200" required /></label>
              <label class="field">變更描述<textarea v-model="changeForm.description" rows="3" maxlength="4000" required></textarea></label>
              <div class="fields two-column">
                <div class="field">
                  <label for="change-type">變更類型</label>
                  <select id="change-type" v-model="changeForm.change_type">
                    <option v-for="(label, value) in types" :key="value" :value="value">{{ label }}</option>
                  </select>
                </div>
                <div class="field">
                  <label for="change-minutes">預估額外工時（分鐘）</label>
                  <input v-if="clarification" id="change-minutes" type="number" value="0" readonly />
                  <input v-else id="change-minutes" v-model.number="changeForm.estimated_minutes" type="number" min="1" max="60000" step="1" required />
                </div>
              </div>
              <div v-if="needsBaseline" class="field">
                <label for="change-baseline">關聯基準</label>
                <select id="change-baseline" v-model="changeForm.scope_item" required>
                  <option value="" disabled>選擇原始基準</option>
                  <option v-for="item in detail.project.scope_items" :key="item.id" :value="item.id">{{ item.title }}</option>
                </select>
              </div>
              <label class="field">判定理由<textarea v-model="changeForm.classification_reason" rows="2" maxlength="4000" required></textarea></label>
              <div class="actions">
                <button class="action" type="submit">{{ savingChange ? '儲存中…' : '儲存評估' }}</button>
                <button class="secondary" type="button" @click="cancelChangeForm">取消</button>
              </div>
            </fieldset>
          </form>
          <p v-if="!detail.changes.length" class="panel state muted" role="status">目前沒有變更評估。</p>

          <article v-for="change in detail.changes" :key="change.id" class="panel workspace-panel change-card" :aria-labelledby="'change-' + change.id">
            <div class="section-head">
              <div>
                <div class="tags">
                  <span class="tag" :class="'status-' + change.status.toLowerCase()">{{ statuses[change.status] }}</span>
                  <span class="tag">{{ change.scope_classification === 'IN_SCOPE' ? '約定範圍內' : '超出約定範圍' }}</span>
                </div>
                <h3 :id="'change-' + change.id">{{ change.title }}</h3>
              </div>
              <div class="quote"><span>追加費用</span><strong>{{ money(change.additional_fee) }}</strong></div>
            </div>
            <p class="description">{{ change.description }}</p>
            <dl class="change-meta">
              <div><dt>類型</dt><dd>{{ types[change.change_type] }}</dd></div>
              <div><dt>預估額外工時</dt><dd>{{ number.format(change.estimated_minutes) }} 分鐘</dd></div>
              <div><dt>當時的每小時費率</dt><dd>{{ money(change.hourly_rate_snapshot) }}</dd></div>
              <div v-if="change.scope_item"><dt>關聯基準</dt><dd>{{ baselineTitle(change.scope_item) }}</dd></div>
              <div class="reason"><dt>判定理由</dt><dd>{{ change.classification_reason }}</dd></div>
            </dl>
            <p v-if="change.decided_at" class="decided-at">決策時間 <time :datetime="change.decided_at">{{ date.format(new Date(change.decided_at)) }}</time></p>
            <div v-else class="actions decision-actions">
              <button class="secondary" type="button" :disabled="changeActionBusy || !!changeForm"
                :aria-label="'編輯評估 ' + change.title" @click="openChangeForm(change)">編輯</button>
              <button class="secondary" type="button" :disabled="changeActionBusy || !!changeForm"
                :aria-label="'刪除評估 ' + change.title" @click="removeChange(change)">刪除</button>
              <button class="action" type="button" :disabled="changeActionBusy || changeForm?.id === change.id"
                @click="decide(change, 'ACCEPTED')">接受變更</button>
              <button class="secondary" type="button" :disabled="changeActionBusy || changeForm?.id === change.id"
                @click="decide(change, 'REJECTED')">拒絕變更</button>
              <span v-if="deciding === change.id" role="status">處理中…</span>
              <span v-else-if="removingChange === change.id" role="status">刪除中…</span>
            </div>
          </article>
        </section>
      </div>
    </template>
  </main>
</template>

<style scoped>
.page-head, .section-head, .actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 0.75rem;
}

.header-actions { display: flex; align-items: center; gap: 0.75rem; }
.logout-button { padding: 0.375rem 0.625rem; font-size: 0.875rem; white-space: nowrap; }

.page-head { align-items: flex-end; margin-bottom: 1.25rem; }
.page-head > div { min-width: 0; }
.page-head h1 { margin-bottom: 0; overflow-wrap: anywhere; }
.back-link { display: inline-block; margin-bottom: 1rem; font-size: 0.875rem; text-underline-offset: 0.2em; }
.description { color: var(--muted); white-space: pre-wrap; overflow-wrap: anywhere; }
.page-head .description { margin: 0.5rem 0 0; }
h2 { margin: 0; font-size: 1.125rem; line-height: 1.4; }
h3 { margin: 0.5rem 0 0; font-size: 1.125rem; line-height: 1.4; overflow-wrap: anywhere; }

.workspace-panel { padding: 1.25rem; }
.workspace-panel + .project-list { margin-top: 1rem; }
.project-list a { text-underline-offset: 0.25em; }
.form-fields { margin: 0.75rem 0 0; padding: 0; border: none; min-width: 0; }
.fields { display: grid; gap: 0.75rem; }
.two-column { grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); }
.field { display: grid; gap: 0.25rem; margin-bottom: 0.75rem; font-size: 0.875rem; font-weight: 650; }
input, textarea, select {
  width: 100%;
  padding: 0.5rem 0.625rem;
  border: 1px solid #97aaa0;
  border-radius: 0.375rem;
  background: var(--surface);
  color: inherit;
  font: inherit;
  font-weight: 400;
}
input[readonly] { background: var(--subtle); }
textarea { resize: vertical; }
.baseline-entry { margin: 0 0 0.75rem; padding: 0.75rem; min-width: 0; border: 1px solid var(--border); border-radius: 0.375rem; }
.baseline-entry legend { padding-inline: 0.375rem; font-size: 0.875rem; font-weight: 650; }
.actions { justify-content: flex-start; }
.actions + .actions { margin-top: 0.75rem; }
.secondary {
  min-height: 2.5rem;
  padding: 0.5rem 0.875rem;
  border: 1px solid #97aaa0;
  border-radius: 0.375rem;
  background: var(--surface);
  color: var(--accent);
  font-weight: 650;
  cursor: pointer;
}
.secondary:hover { background: var(--subtle); }
button:disabled { cursor: wait; opacity: 0.6; }
.notice, .error { margin: 0; padding: 0.75rem; border-radius: 0.375rem; }
.notice { margin-bottom: 1rem; background: #e4f1e9; color: #174d37; }
.error { background: #fbe9e5; color: #853323; }
.form-fields .error { margin-block: 0.75rem; }
.muted { color: var(--muted); margin: 0; }

.summary { margin-bottom: 1rem; padding: 1.25rem; border-radius: 0.625rem; background: #164b39; color: #fff; }
.summary-values { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 0.75rem; margin: 0.75rem 0 0; }
.summary-values dt { color: #e0eee5; font-size: 0.875rem; }
.summary-values dd { margin: 0.25rem 0 0; font-size: clamp(1.25rem, 4vw, 1.75rem); font-weight: 700; overflow-wrap: anywhere; }

.detail-grid { display: grid; grid-template-columns: minmax(0, 16rem) minmax(0, 1fr); gap: 1rem; align-items: start; }
.detail-error { margin-bottom: 1rem; }
.change-workspace { display: grid; gap: 0.75rem; min-width: 0; }
.change-card .description { margin: 0.75rem 0; }
.tags { display: flex; flex-wrap: wrap; gap: 0.375rem; }
.tag { padding: 0.125rem 0.5rem; border-radius: 0.375rem; background: var(--subtle); font-size: 0.8125rem; }
.status-pending { background: #f9eed6; color: #694b15; }
.status-accepted { background: #e4f1e9; color: #174d37; }
.status-rejected { background: #fbe9e5; color: #853323; }
.quote { display: grid; gap: 0.125rem; text-align: right; }
.quote span, .change-meta dt, .decided-at { color: var(--muted); font-size: 0.875rem; }
.quote strong { font-size: 1.375rem; font-variant-numeric: tabular-nums; }
.change-meta { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 0.5rem 0.75rem; margin: 0.75rem 0; }
.change-meta dd { margin: 0; white-space: pre-wrap; overflow-wrap: anywhere; }
.reason { grid-column: 1 / -1; }
.decided-at, .decision-actions { border-top: 1px solid var(--border); margin: 0.875rem 0 0; padding-top: 0.75rem; }

@media (max-width: 44rem) {
  .detail-grid, .two-column { grid-template-columns: minmax(0, 1fr); }
  .workspace-panel { padding: 1rem; }
}
</style>
