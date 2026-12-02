import { useEffect, useRef, useState, type FormEvent } from "react"
import { api, Citation, DocumentRecord, message, modes, pdfUrl, ResponseData, SearchMode } from "./api"
import { ErrorNote } from "./Shared"

function Answer({ data }: { data: ResponseData }) {
  if (!data.status) return null
  const sources = data.citations ?? []
  const byLabel = new Map(sources.map(c => [c.label, c]))
  const title = { answered: "Ответ по источникам", insufficient: "Недостаточно оснований для ответа", unavailable: "Генерация ответа недоступна" }[data.status]
  return <section className="answer"><h2>{title}</h2>
    <p>{data.answer?.split(/(\[\d+\])/).map((part, i) => {
      const c = byLabel.get(part)
      return c ? <a key={i} href={pdfUrl(c.document_id, c.page)} target="_blank" rel="noreferrer" aria-label={`Источник ${part}, страница ${c.page}`}>{part}</a> : part
    })}</p>
    {sources.length > 0 && <ul className="sources">{sources.map((c: Citation) => <li key={c.label}>
      <a href={pdfUrl(c.document_id, c.page)} target="_blank" rel="noreferrer">{c.label} {c.document_title} · стр. {c.page} ↗</a>
      <blockquote>{c.quote}</blockquote></li>)}</ul>}
  </section>
}

export function Search({ docs, initialDocument }: { docs: DocumentRecord[]; initialDocument: string }) {
  const [question, setQuestion] = useState("")
  const [mode, setMode] = useState<SearchMode>("hybrid")
  const [doc, setDoc] = useState(initialDocument)
  const [language, setLanguage] = useState("")
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const [data, setData] = useState<ResponseData | null>(null)
  const [asked, setAsked] = useState("")
  const controller = useRef<AbortController | null>(null)
  useEffect(() => () => controller.current?.abort(), [])
  const ready = docs.filter(d => d.status === "ready")
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const value = question.trim()
    if (!value || busy) return
    const action = ((event.nativeEvent as SubmitEvent).submitter as HTMLButtonElement | null)?.value || "ask"
    const token = new AbortController()
    controller.current = token
    setBusy(true); setError(""); setData(null); setAsked(value)
    try {
      setData(await api<ResponseData>("/" + action, {
        method: "POST", headers: { "Content-Type": "application/json" }, signal: token.signal,
        body: JSON.stringify({ question: value, mode, document_id: doc || null, language: language || null, limit: 10 }),
      }))
    } catch (e) { if (!token.signal.aborted) setError(message(e)) }
    finally { if (!token.signal.aborted) setBusy(false) }
  }
  return <>
    <div className="page-heading"><div><h1>Поиск по статьям</h1>
    <p>Задайте вопрос на русском или английском и проверьте ответ по страницам публикаций.</p></div></div>
    <form className="query-form" onSubmit={submit}>
      <label className="label" htmlFor="question">Вопрос</label>
      <textarea id="question" required maxLength={2000} rows={2} placeholder="Что вы хотите узнать из статей?" value={question} onChange={e => setQuestion(e.target.value)}/>
      <div className="filters">
        <label>Режим поиска<select value={mode} onChange={e => setMode(e.target.value as SearchMode)}>{Object.entries(modes).map(([m, label]) => <option key={m} value={m}>{label}</option>)}</select></label>
        <label>Документ<select value={doc} onChange={e => setDoc(e.target.value)}><option value="">Вся библиотека</option>{ready.map(d => <option key={d.id} value={d.id}>{d.title}</option>)}</select></label>
        <label>Язык статьи<select value={language} onChange={e => setLanguage(e.target.value)}><option value="">Любой язык</option><option value="ru">Русский</option><option value="en">Английский</option></select></label>
      </div>
      <div className="actions"><button type="submit" className="primary" value="ask" disabled={busy || !question.trim()}>Получить ответ <span aria-hidden="true">→</span></button>
      <button type="submit" value="search" className="secondary" disabled={busy || !question.trim()}>Найти фрагменты</button></div>
    </form>
    <ErrorNote error={error}/>
    {busy && <p className="notice" role="status">Обрабатываем запрос…</p>}
    {data && <div aria-live="polite">
      <div className="result-heading"><span>Результаты запроса</span><h2>{asked}</h2></div>
      <Answer data={data}/>
      <div className="section-heading"><h2>Фрагменты <span className="count">{data.results.length}</span></h2>
      <small>{Math.round(data.latency_ms)} мс</small></div>
      {!data.results.length && <div className="empty"><h3>Фрагменты не найдены</h3><p>Попробуйте изменить вопрос или фильтры.</p></div>}
      <ol className="hits">{data.results.map(hit => <li key={hit.chunk_id}>
        <a href={pdfUrl(hit.document_id, hit.page)} target="_blank" rel="noreferrer">{hit.document_title} · стр. {hit.page} ↗</a>
        <p>{hit.text}</p><small>{modes[hit.mode]} · Оценка {hit.score.toLocaleString("ru", { maximumFractionDigits: 5 })}</small>
      </li>)}</ol>
    </div>}
  </>
}
