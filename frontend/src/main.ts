import './style.css'

/* ------------------------------------------------------------------ types */

type Method = 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'

interface Task {
  id: number
  title: string
  done: boolean
}

interface Instruction {
  endpoint: string
  method: Method
  params: Record<string, unknown>
}

interface FlowResponse {
  transcription: string
  instruction: Instruction
  result: unknown
}

interface HistoryEntry {
  id: number
  at: string
  source: 'voice' | 'typed'
  transcription: string
  instruction: Instruction | null
  result: unknown
  error: string | null
}

type Phase = 'idle' | 'recording' | 'processing'
type Filter = 'all' | 'open' | 'done'

/* ------------------------------------------------------------------ config */

const API_BASE_URL = normalizeBaseUrl(import.meta.env.VITE_API_BASE_URL ?? '')
const MAX_RECORDING_MS = 20_000
const RECORDING_TIMESLICE_MS = 250
const REQUEST_TIMEOUT_MS = 45_000
const STORE = {
  lang: 'voice-command-api.transcribe-language',
  history: 'voice-command-api.history',
  tasks: 'voice-command-api.tasks-copy',
  filter: 'voice-command-api.filter',
}
const EXAMPLES = [
  'Add buy groceries to my list',
  'Show me all my tasks',
  'Mark task 1 as done',
  'Rename task 2 to call the dentist',
  'Delete task 1',
]

const supportsAudio = Boolean(navigator.mediaDevices?.getUserMedia) && typeof MediaRecorder !== 'undefined'

/* ------------------------------------------------------------------ state */

const state = {
  phase: 'idle' as Phase,
  status: supportsAudio ? 'Tap the button and say a command.' : 'This browser cannot record audio. Type a command instead.',
  elapsedMs: 0,
  level: 0,
  tasks: loadJson<Task[]>(STORE.tasks, []),
  tasksFromCache: true,
  backendOnline: null as boolean | null,
  filter: (localStorage.getItem(STORE.filter) as Filter) || 'all',
  history: loadJson<HistoryEntry[]>(STORE.history, []),
  highlightId: null as number | null,
  toast: null as { kind: 'ok' | 'error'; text: string } | null,
}

/* ------------------------------------------------------------------ layout */

const app = mustQuery<HTMLDivElement>('#app')
app.innerHTML = `
  <header class="topbar">
    <div class="brand">
      <span class="brand-mark" aria-hidden="true">●</span>
      <div>
        <h1>Voice Tasks</h1>
        <p>Say it, and your list updates.</p>
      </div>
    </div>
    <span id="server-pill" class="pill">Checking server…</span>
  </header>

  <main class="layout">
    <section class="card recorder" aria-labelledby="recorder-title">
      <h2 id="recorder-title" class="card-title">Speak a command</h2>

      <div class="mic-stage">
        <svg class="ring" viewBox="0 0 220 220" aria-hidden="true">
          <circle class="ring-track" cx="110" cy="110" r="100" />
          <circle id="ring-progress" class="ring-progress" cx="110" cy="110" r="100" />
        </svg>
        <div id="level" class="level" aria-hidden="true"></div>
        <button id="mic" class="mic" type="button" aria-describedby="status">
          <span id="mic-icon" class="mic-icon" aria-hidden="true"></span>
          <span id="mic-label" class="mic-label">Start</span>
        </button>
      </div>

      <p id="timer" class="timer" aria-hidden="true">0:00 / 0:20</p>
      <p id="status" class="status" role="status" aria-live="polite"></p>
      <p class="hint">Shortcut: press <kbd>Space</kbd> to start or stop.</p>

      <div class="heard" id="heard" hidden>
        <span class="eyebrow">Backend heard</span>
        <p id="heard-text"></p>
        <code id="heard-route"></code>
      </div>

      <details class="more">
        <summary>Language and typed commands</summary>
        <label class="field">
          <span>Transcription language</span>
          <select id="lang">
            <option value="">Auto-detect</option>
            <option value="en">English</option>
            <option value="es">Español</option>
            <option value="fr">Français</option>
            <option value="pt">Português</option>
            <option value="de">Deutsch</option>
            <option value="it">Italiano</option>
          </select>
        </label>
        <form id="typed-form" class="typed">
          <label class="field">
            <span>Or type the command (sent to the same backend flow)</span>
            <input id="typed" type="text" autocomplete="off" placeholder="add buy groceries to my list" />
          </label>
          <button class="btn" type="submit">Send</button>
        </form>
        <div class="examples" aria-label="Example commands">
          ${EXAMPLES.map((e) => `<button type="button" class="chip" data-example="${escapeHtml(e)}">${escapeHtml(e)}</button>`).join('')}
        </div>
      </details>
    </section>

    <section class="card tasks" aria-labelledby="tasks-title">
      <div class="card-head">
        <h2 id="tasks-title" class="card-title">My list</h2>
        <button id="refresh" class="icon-btn" type="button" title="Reload from the server" aria-label="Reload list">↻</button>
      </div>
      <p id="task-summary" class="summary"></p>
      <div class="filters" role="tablist" aria-label="Filter tasks">
        <button type="button" role="tab" data-filter="all">All</button>
        <button type="button" role="tab" data-filter="open">To do</button>
        <button type="button" role="tab" data-filter="done">Done</button>
      </div>
      <p id="cache-note" class="cache-note" hidden></p>
      <ul id="task-list" class="task-list"></ul>
      <form id="add-form" class="add">
        <input id="add-title" type="text" autocomplete="off" placeholder="Add a task by typing…" aria-label="New task title" />
        <button class="btn" type="submit">Add</button>
      </form>
    </section>

    <section class="card history" aria-labelledby="history-title">
      <div class="card-head">
        <h2 id="history-title" class="card-title">Command history</h2>
        <button id="clear-history" class="link" type="button">Clear</button>
      </div>
      <ol id="history-list" class="history-list"></ol>
    </section>
  </main>

  <div id="toast" class="toast" role="alert" hidden></div>
`

const el = {
  pill: mustQuery<HTMLSpanElement>('#server-pill'),
  mic: mustQuery<HTMLButtonElement>('#mic'),
  micIcon: mustQuery<HTMLSpanElement>('#mic-icon'),
  micLabel: mustQuery<HTMLSpanElement>('#mic-label'),
  ring: mustQuery<SVGCircleElement>('#ring-progress'),
  level: mustQuery<HTMLDivElement>('#level'),
  timer: mustQuery<HTMLParagraphElement>('#timer'),
  status: mustQuery<HTMLParagraphElement>('#status'),
  heard: mustQuery<HTMLDivElement>('#heard'),
  heardText: mustQuery<HTMLParagraphElement>('#heard-text'),
  heardRoute: mustQuery<HTMLElement>('#heard-route'),
  lang: mustQuery<HTMLSelectElement>('#lang'),
  typedForm: mustQuery<HTMLFormElement>('#typed-form'),
  typed: mustQuery<HTMLInputElement>('#typed'),
  refresh: mustQuery<HTMLButtonElement>('#refresh'),
  summary: mustQuery<HTMLParagraphElement>('#task-summary'),
  cacheNote: mustQuery<HTMLParagraphElement>('#cache-note'),
  taskList: mustQuery<HTMLUListElement>('#task-list'),
  addForm: mustQuery<HTMLFormElement>('#add-form'),
  addTitle: mustQuery<HTMLInputElement>('#add-title'),
  historyList: mustQuery<HTMLOListElement>('#history-list'),
  clearHistory: mustQuery<HTMLButtonElement>('#clear-history'),
  toast: mustQuery<HTMLDivElement>('#toast'),
}

const RING_LENGTH = 2 * Math.PI * 100
el.ring.style.strokeDasharray = `${RING_LENGTH}`

/* ------------------------------------------------------------------ events */

el.lang.value = localStorage.getItem(STORE.lang) ?? ''
el.lang.addEventListener('change', () => {
  if (el.lang.value) localStorage.setItem(STORE.lang, el.lang.value)
  else localStorage.removeItem(STORE.lang)
})

el.mic.addEventListener('click', () => toggleRecording())

document.addEventListener('keydown', (event) => {
  const target = event.target as HTMLElement
  const typing = ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName) || target.isContentEditable
  if (event.code === 'Space' && !typing && !event.repeat) {
    event.preventDefault()
    toggleRecording()
  }
  if (event.key === 'Escape' && state.phase === 'recording') stopRecording()
})

el.typedForm.addEventListener('submit', (event) => {
  event.preventDefault()
  const text = el.typed.value.trim()
  if (!text) return
  el.typed.value = ''
  void runTyped(text)
})

app.addEventListener('click', (event) => {
  const target = (event.target as HTMLElement).closest<HTMLElement>('[data-example],[data-filter],[data-toggle],[data-delete]')
  if (!target) return
  if (target.dataset.example) {
    el.typed.value = target.dataset.example
    el.typed.focus()
  } else if (target.dataset.filter) {
    state.filter = target.dataset.filter as Filter
    localStorage.setItem(STORE.filter, state.filter)
    render()
  } else if (target.dataset.toggle) {
    void toggleTask(Number(target.dataset.toggle))
  } else if (target.dataset.delete) {
    void deleteTask(Number(target.dataset.delete))
  }
})

el.addForm.addEventListener('submit', (event) => {
  event.preventDefault()
  const title = el.addTitle.value.trim()
  if (!title) return
  el.addTitle.value = ''
  void addTask(title)
})

el.refresh.addEventListener('click', () => void loadTasks(true))

el.clearHistory.addEventListener('click', () => {
  state.history = []
  saveJson(STORE.history, state.history)
  render()
})

render()
void loadTasks()

/* ------------------------------------------------------------------ recording */

let recorder: MediaRecorder | null = null
let chunks: BlobPart[] = []
let stream: MediaStream | null = null
let startedAt = 0
let frame = 0
let audioCtx: AudioContext | null = null
let analyser: AnalyserNode | null = null

function toggleRecording(): void {
  if (state.phase === 'processing') return
  if (state.phase === 'recording') stopRecording()
  else void startRecording()
}

async function startRecording(): Promise<void> {
  if (!supportsAudio) {
    showToast('error', 'This browser cannot record audio. Use "Type the command" below.')
    return
  }
  try {
    chunks = []
    stream = await navigator.mediaDevices.getUserMedia({ audio: true })
    const mimeType = ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4', 'audio/ogg;codecs=opus'].find((t) =>
      MediaRecorder.isTypeSupported(t),
    )
    recorder = mimeType ? new MediaRecorder(stream, { mimeType }) : new MediaRecorder(stream)
    recorder.ondataavailable = (e) => e.data.size > 0 && chunks.push(e.data)
    recorder.onstop = () => void finishRecording()
    recorder.start(RECORDING_TIMESLICE_MS)
    startLevelMeter(stream)

    startedAt = performance.now()
    state.phase = 'recording'
    state.status = 'Listening… tap again to stop.'
    tick()
    render()
  } catch (error) {
    cleanup()
    const denied = error instanceof DOMException && error.name === 'NotAllowedError'
    state.status = denied ? 'Microphone permission was blocked.' : 'Could not start the microphone.'
    showToast(
      'error',
      denied ? 'Allow the microphone in your browser (padlock icon in the address bar), then try again.' : toErrorMessage(error),
    )
    render()
  }
}

function stopRecording(): void {
  if (recorder && recorder.state === 'recording') {
    recorder.requestData()
    recorder.stop()
  }
}

function tick(): void {
  if (state.phase !== 'recording') return
  state.elapsedMs = performance.now() - startedAt
  if (analyser) {
    const data = new Uint8Array(analyser.fftSize)
    analyser.getByteTimeDomainData(data)
    let peak = 0
    for (const v of data) peak = Math.max(peak, Math.abs(v - 128))
    state.level = Math.min(1, peak / 64)
  }
  if (state.elapsedMs >= MAX_RECORDING_MS) {
    state.status = '20 seconds reached. Sending…'
    stopRecording()
  }
  renderRecorder()
  frame = requestAnimationFrame(tick)
}

function startLevelMeter(source: MediaStream): void {
  try {
    audioCtx = new AudioContext()
    analyser = audioCtx.createAnalyser()
    analyser.fftSize = 512
    audioCtx.createMediaStreamSource(source).connect(analyser)
  } catch {
    analyser = null
  }
}

async function finishRecording(): Promise<void> {
  const type = recorder?.mimeType || 'audio/webm'
  const blob = new Blob(chunks, { type })
  cleanup()
  if (!blob.size || state.elapsedMs < 400) {
    state.phase = 'idle'
    state.status = 'That was too short. Hold on a moment and speak clearly.'
    render()
    return
  }
  const form = new FormData()
  form.append('file', blob, inferFilename(type))
  if (el.lang.value) form.append('language', el.lang.value)
  await runFlow('voice', { method: 'POST', body: form })
}

function cleanup(): void {
  cancelAnimationFrame(frame)
  stream?.getTracks().forEach((t) => t.stop())
  void audioCtx?.close().catch(() => undefined)
  stream = null
  recorder = null
  audioCtx = null
  analyser = null
  chunks = []
  state.level = 0
}

/* ------------------------------------------------------------------ backend flow */

async function runTyped(text: string): Promise<void> {
  if (state.phase !== 'idle') return
  await runFlow('typed', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ transcription: text }),
  }, text)
}

async function runFlow(source: HistoryEntry['source'], init: RequestInit, typedText = ''): Promise<void> {
  state.phase = 'processing'
  state.status = source === 'voice' ? 'Transcribing and running your command…' : 'Running your command…'
  render()

  const entry: HistoryEntry = {
    id: Date.now(),
    at: new Date().toISOString(),
    source,
    transcription: typedText,
    instruction: null,
    result: null,
    error: null,
  }

  try {
    const data = (await api('/transcribe', init)) as FlowResponse
    entry.transcription = data.transcription
    entry.instruction = { ...data.instruction, method: data.instruction.method.toUpperCase() as Method }
    entry.result = data.result
    state.status = describe(entry)
    showToast('ok', state.status)
    applyResult(entry)
  } catch (error) {
    entry.error = toErrorMessage(error)
    state.status = 'That command did not work.'
    showToast('error', entry.error)
  } finally {
    state.history = [entry, ...state.history].slice(0, 50)
    saveJson(STORE.history, state.history)
    state.phase = 'idle'
    state.elapsedMs = 0
    render()
    void loadTasks()
  }
}

/** Highlight the task the command touched so the change is easy to see. */
function applyResult(entry: HistoryEntry): void {
  const r = entry.result as Partial<Task> | null
  state.highlightId = r && typeof r === 'object' && typeof r.id === 'number' ? r.id : null
  window.setTimeout(() => {
    state.highlightId = null
    renderTasks()
  }, 2500)
}

function describe(entry: HistoryEntry): string {
  const i = entry.instruction
  if (!i) return 'Done.'
  const r = entry.result as Partial<Task> | Task[] | null
  if (i.method === 'GET') return Array.isArray(r) ? `You have ${r.length} task${r.length === 1 ? '' : 's'}.` : 'Here is your list.'
  if (i.method === 'POST' && r && !Array.isArray(r)) return `Added “${r.title}”.`
  if (i.method === 'DELETE') return 'Task deleted.'
  if ((i.method === 'PATCH' || i.method === 'PUT') && r && !Array.isArray(r))
    return r.done ? `Marked “${r.title}” as done.` : `Updated “${r.title}”.`
  return 'Done.'
}

/* ------------------------------------------------------------------ list actions (REST) */

async function loadTasks(announce = false): Promise<void> {
  try {
    state.tasks = (await api('/tasks', { method: 'GET' })) as Task[]
    state.tasksFromCache = false
    state.backendOnline = true
    saveJson(STORE.tasks, state.tasks)
    if (announce) showToast('ok', 'List reloaded.')
  } catch {
    state.backendOnline = false
    state.tasksFromCache = true
  }
  render()
}

async function addTask(title: string): Promise<void> {
  await mutate(() => api('/tasks', jsonInit('POST', { title })), `Added “${title}”.`)
}

async function toggleTask(id: number): Promise<void> {
  const task = state.tasks.find((t) => t.id === id)
  if (!task) return
  // optimistic update so the checkbox feels instant
  task.done = !task.done
  renderTasks()
  await mutate(() => api(`/tasks/${id}`, jsonInit('PATCH', { done: task.done })), null)
}

async function deleteTask(id: number): Promise<void> {
  const task = state.tasks.find((t) => t.id === id)
  await mutate(() => api(`/tasks/${id}`, { method: 'DELETE' }), task ? `Deleted “${task.title}”.` : 'Deleted.')
}

async function mutate(call: () => Promise<unknown>, success: string | null): Promise<void> {
  try {
    await call()
    if (success) showToast('ok', success)
  } catch (error) {
    showToast('error', toErrorMessage(error))
  }
  await loadTasks()
}

/* ------------------------------------------------------------------ http */

async function api(path: string, init: RequestInit): Promise<unknown> {
  const controller = new AbortController()
  const timer = window.setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS)
  let response: Response
  try {
    response = await fetch(`${API_BASE_URL}${path}`, { ...init, signal: controller.signal })
  } catch (error) {
    state.backendOnline = false
    if (error instanceof DOMException && error.name === 'AbortError') throw new Error('The server took too long to answer.')
    throw new Error(`Can't reach the API at ${API_BASE_URL}. Is the backend running and is port 8000 public?`)
  } finally {
    window.clearTimeout(timer)
  }
  state.backendOnline = true
  const text = await response.text()
  let data: unknown = null
  try {
    data = text ? JSON.parse(text) : null
  } catch {
    data = text
  }
  if (!response.ok) {
    const detail = data && typeof data === 'object' && 'detail' in data ? (data as { detail: unknown }).detail : data
    throw new Error(typeof detail === 'string' ? detail : `Request failed (${response.status}).`)
  }
  return data
}

function jsonInit(method: Method, body: unknown): RequestInit {
  return { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }
}

/* ------------------------------------------------------------------ render */

function render(): void {
  renderRecorder()
  renderTasks()
  renderHistory()
  el.pill.textContent =
    state.backendOnline === null ? 'Checking server…' : state.backendOnline ? 'Server connected' : 'Server offline'
  el.pill.dataset.state = state.backendOnline === null ? 'pending' : state.backendOnline ? 'ok' : 'down'
}

function renderRecorder(): void {
  const { phase } = state
  app.dataset.phase = phase
  el.mic.disabled = phase === 'processing'
  el.mic.setAttribute('aria-pressed', String(phase === 'recording'))
  el.mic.setAttribute('aria-label', phase === 'recording' ? 'Stop recording' : 'Start recording')
  el.micLabel.textContent = phase === 'recording' ? 'Stop' : phase === 'processing' ? 'Working' : 'Start'
  el.micIcon.dataset.icon = phase === 'recording' ? 'stop' : phase === 'processing' ? 'spin' : 'mic'

  const progress = phase === 'recording' ? Math.min(1, state.elapsedMs / MAX_RECORDING_MS) : 0
  el.ring.style.strokeDashoffset = `${RING_LENGTH * (1 - progress)}`
  el.level.style.transform = `scale(${1 + state.level * 0.35})`
  el.level.style.opacity = phase === 'recording' ? `${0.25 + state.level * 0.6}` : '0'

  const secs = Math.floor(state.elapsedMs / 1000)
  el.timer.textContent = `0:${String(secs).padStart(2, '0')} / 0:20`
  el.timer.dataset.warn = String(phase === 'recording' && state.elapsedMs > 15_000)
  el.status.textContent = state.status
  el.typed.disabled = phase !== 'idle'

  const last = state.history[0]
  el.heard.hidden = !last
  if (last) {
    el.heardText.textContent = last.transcription ? `“${last.transcription}”` : '(nothing transcribed)'
    el.heardRoute.textContent = last.instruction
      ? `${last.instruction.method} ${last.instruction.endpoint} ${JSON.stringify(last.instruction.params)}`
      : last.error ?? ''
    el.heard.dataset.error = String(Boolean(last.error))
  }
}

function renderTasks(): void {
  const open = state.tasks.filter((t) => !t.done).length
  const done = state.tasks.length - open
  el.summary.textContent = state.tasks.length
    ? `${open} to do · ${done} done`
    : 'No tasks yet. Try saying “Add buy groceries to my list”.'

  app.querySelectorAll<HTMLButtonElement>('[data-filter]').forEach((b) => {
    b.setAttribute('aria-selected', String(b.dataset.filter === state.filter))
  })

  el.cacheNote.hidden = !(state.tasksFromCache && state.backendOnline === false)
  el.cacheNote.textContent = state.tasks.length
    ? 'Server offline: showing your last saved copy of the list.'
    : 'Server offline.'

  const visible = state.tasks.filter((t) => (state.filter === 'all' ? true : state.filter === 'done' ? t.done : !t.done))
  el.taskList.innerHTML = visible.length
    ? visible
        .map(
          (t) => `
      <li class="task ${t.done ? 'is-done' : ''} ${state.highlightId === t.id ? 'is-new' : ''}">
        <button type="button" class="check" data-toggle="${t.id}" role="checkbox" aria-checked="${t.done}"
          aria-label="${t.done ? 'Mark as not done' : 'Mark as done'}: ${escapeHtml(t.title)}">${t.done ? '✓' : ''}</button>
        <span class="task-title">${escapeHtml(t.title)}</span>
        <span class="task-id">#${t.id}</span>
        <button type="button" class="del" data-delete="${t.id}" aria-label="Delete ${escapeHtml(t.title)}">✕</button>
      </li>`,
        )
        .join('')
    : `<li class="empty">${state.tasks.length ? 'Nothing here with this filter.' : 'Your list is empty.'}</li>`
}

function renderHistory(): void {
  el.clearHistory.hidden = state.history.length === 0
  el.historyList.innerHTML = state.history.length
    ? state.history
        .map((h) => {
          const time = new Date(h.at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
          const route = h.instruction
            ? `<span class="method m-${h.instruction.method.toLowerCase()}">${h.instruction.method}</span> <code>${escapeHtml(h.instruction.endpoint)}</code>`
            : ''
          return `
        <li class="hist ${h.error ? 'is-error' : ''}">
          <div class="hist-top">
            <span class="src">${h.source === 'voice' ? '🎙 Voice' : '⌨ Typed'}</span>
            <time datetime="${h.at}">${time}</time>
          </div>
          <p class="hist-text">${h.transcription ? `“${escapeHtml(h.transcription)}”` : '<em>No transcription</em>'}</p>
          ${route ? `<p class="hist-route">${route}</p>` : ''}
          ${h.error ? `<p class="hist-error">${escapeHtml(h.error)}</p>` : ''}
          ${
            h.instruction && !h.error
              ? `<details><summary>API response</summary><pre>${escapeHtml(JSON.stringify(h.result, null, 2))}</pre></details>`
              : ''
          }
        </li>`
        })
        .join('')
    : '<li class="empty">Your commands will appear here, with what the backend heard and what it did.</li>'
}

let toastTimer = 0
function showToast(kind: 'ok' | 'error', text: string): void {
  state.toast = { kind, text }
  el.toast.textContent = text
  el.toast.dataset.kind = kind
  el.toast.hidden = false
  window.clearTimeout(toastTimer)
  toastTimer = window.setTimeout(() => (el.toast.hidden = true), kind === 'error' ? 6000 : 3000)
}

/* ------------------------------------------------------------------ helpers */

function inferFilename(mime: string): string {
  if (mime.includes('ogg')) return 'command.ogg'
  if (mime.includes('mp4') || mime.includes('m4a')) return 'command.m4a'
  return 'command.webm'
}

function normalizeBaseUrl(value: string): string {
  const trimmed = value.trim()
  if (!trimmed) throw new Error('Missing VITE_API_BASE_URL. Add it to frontend/.env.')
  return trimmed.replace(/\/+$/, '')
}

function loadJson<T>(key: string, fallback: T): T {
  try {
    const raw = localStorage.getItem(key)
    return raw ? (JSON.parse(raw) as T) : fallback
  } catch {
    return fallback
  }
}

function saveJson(key: string, value: unknown): void {
  try {
    localStorage.setItem(key, JSON.stringify(value))
  } catch {
    /* storage full or blocked: the app still works without it */
  }
}

function toErrorMessage(error: unknown): string {
  return error instanceof Error ? error.message : 'Something unexpected happened.'
}

function escapeHtml(value: string): string {
  return value
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;')
}

function mustQuery<T extends Element>(selector: string): T {
  const node = document.querySelector<T>(selector)
  if (!node) throw new Error(`Missing element: ${selector}`)
  return node
}
