<script setup>
import { computed, nextTick, ref } from 'vue'

const props = defineProps({
  items: { type: Array, required: true },
  changes: { type: Array, required: true },
  saving: Boolean,
})
const emit = defineEmits(['create', 'save', 'remove', 'editing'])

const draft = ref(null)
const titleField = ref(null)
const referencedIds = computed(() => new Set(props.changes.map(change => change.scope_item)))

async function openEditor(item = null) {
  draft.value = { id: item?.id ?? null, title: item?.title ?? '', description: item?.description ?? '' }
  emit('editing')
  await nextTick()
  titleField.value?.focus()
}

function save() {
  const { id, title, description } = draft.value
  if (id === null) emit('create', { title, description })
  else emit('save', id, { title, description })
}

function cancel() {
  draft.value = null
  emit('editing')
}

function confirmRemoval(item) {
  if (window.confirm(`永久刪除原始基準「${item.title}」？`)) emit('remove', item.id)
}
</script>

<template>
  <section class="panel workspace-panel baseline" aria-labelledby="baseline-heading">
    <div class="baseline-heading">
      <h2 id="baseline-heading">原始基準</h2>
      <button v-if="!draft" class="secondary" type="button" :disabled="saving" @click="openEditor()">新增基準項目</button>
    </div>

    <form v-if="draft" class="baseline-editor" :aria-label="draft.id === null ? '新增原始基準' : '編輯原始基準'"
      @submit.prevent="save">
      <fieldset :disabled="saving">
        <label>基準標題<input ref="titleField" v-model="draft.title" maxlength="200" required /></label>
        <label>基準說明<textarea v-model="draft.description" maxlength="4000" rows="3"></textarea></label>
        <div class="baseline-actions">
          <button class="action" type="submit">{{ saving ? '儲存中…' : '儲存基準' }}</button>
          <button class="secondary" type="button" @click="cancel">取消</button>
        </div>
      </fieldset>
    </form>

    <ol v-if="items.length" class="baseline-list">
      <li v-for="item in items" :key="item.id">
        <strong>{{ item.title }}</strong>
        <p v-if="item.description" class="description">{{ item.description }}</p>
        <p v-if="referencedIds.has(item.id)" class="restriction">已被變更評估引用，無法編輯或刪除。</p>
        <template v-else>
          <div class="baseline-actions">
            <button class="secondary" type="button" :disabled="saving || !!draft"
              :aria-label="'編輯基準 ' + item.title" @click="openEditor(item)">編輯</button>
            <button class="secondary" type="button" :disabled="saving || !!draft || items.length === 1"
              :aria-label="'刪除基準 ' + item.title" @click="confirmRemoval(item)">刪除</button>
          </div>
          <p v-if="items.length === 1" class="restriction">專案至少須保留一項原始基準。</p>
        </template>
      </li>
    </ol>
    <p v-else role="status" class="description">目前沒有基準項目。</p>
  </section>
</template>

<style scoped>
h2 { margin: 0; font-size: 1.125rem; line-height: 1.4; }
.baseline-heading { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 0.5rem; }
.baseline-list { margin: 0.875rem 0 0; padding-inline-start: 1.5rem; }
.baseline-list li { padding-block: 0.5rem; overflow-wrap: anywhere; }
.baseline-list li + li { border-top: 1px solid var(--border); }
.baseline-list p { margin: 0.25rem 0 0; }
.description { color: var(--muted); white-space: pre-wrap; overflow-wrap: anywhere; }
.restriction { color: var(--muted); font-size: 0.8125rem; }
.baseline-actions { display: flex; flex-wrap: wrap; gap: 0.5rem; margin-top: 0.5rem; }

.baseline-editor { margin-top: 0.75rem; }
.baseline-editor fieldset { margin: 0; padding: 0; border: 0; min-width: 0; }
.baseline-editor label { display: grid; gap: 0.25rem; margin-bottom: 0.75rem; font-size: 0.875rem; font-weight: 650; }
.baseline-editor input, .baseline-editor textarea {
  width: 100%;
  padding: 0.5rem 0.625rem;
  border: 1px solid #97aaa0;
  border-radius: 0.375rem;
  background: var(--surface);
  color: inherit;
  font: inherit;
  font-weight: 400;
}
.baseline-editor textarea { resize: vertical; }

.secondary {
  min-height: 2.5rem;
  padding: 0.375rem 0.625rem;
  border: 1px solid #97aaa0;
  border-radius: 0.375rem;
  background: var(--surface);
  color: var(--accent);
  font-weight: 650;
  cursor: pointer;
}
.secondary:enabled:hover { background: var(--subtle); }
button:disabled { cursor: not-allowed; opacity: 0.6; }
</style>
