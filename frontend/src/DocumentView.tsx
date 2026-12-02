import { useEffect, useState } from "react"
import { api, Chunk, DocumentRecord, message, pdfUrl } from "./api"
import { ErrorNote, Languages, Status } from "./Shared"

export function DocumentView({ id, refresh }: { id: string; refresh: () => void }) {
  const [doc, setDoc] = useState<DocumentRecord | null>(null)
  const [error, setError] = useState("")
  const [items, setItems] = useState<Chunk[]>([])
  const [offset, setOffset] = useState(0)
  const [more, setMore] = useState(false)
  const [loading, setLoading] = useState(true)
  const [confirm, setConfirm] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const [retry, setRetry] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    let timer: ReturnType<typeof setTimeout>
    const load = async () => {
      try {
        const d = await api<DocumentRecord>("/documents/" + encodeURIComponent(id), {signal: controller.signal})
        if (controller.signal.aborted) return
        setDoc(d); setError("")
        if (d.status === "ready") {
          const chunks = await api<Chunk[]>(`/documents/${encodeURIComponent(id)}/chunks?limit=11&offset=${offset}`, {signal: controller.signal})
          setItems(chunks.slice(0, 10)); setMore(chunks.length > 10)
        } else if (d.status !== "failed") timer = setTimeout(load, 1500)
      } catch (e) { if (!controller.signal.aborted) setError(message(e)) }
      finally { if (!controller.signal.aborted) setLoading(false) }
    }
    setLoading(true); void load()
    return () => { controller.abort(); clearTimeout(timer) }
  }, [id, offset, retry])
  async function remove() {
    setDeleting(true); setError("")
    try {
      await api("/documents/" + encodeURIComponent(id), {method: "DELETE"})
      refresh(); window.location.hash = "library"
    } catch (e) { setError(message(e)); setDeleting(false) }
  }
  return <>
    <a className="back" href="#library">← Библиотека</a>
    <ErrorNote error={error}/>
    {!!error && <button className="secondary" onClick={() => setRetry(i => i + 1)}>Повторить запрос</button>}
    {loading && !doc && <p role="status">Загружаем статью…</p>}
    {doc && <>
      <div className="page-heading"><div><h1>{doc.title}</h1><p>{doc.original_name}</p></div></div>
      <dl className="metadata">
        <div><dt>Статус</dt><dd><Status value={doc.status}/></dd></div>
        <div><dt>Страниц</dt><dd>{doc.page_count ?? "—"}</dd></div>
        <div><dt>Язык</dt><dd><Languages code={doc.language}/></dd></div>
        <div><dt>Размер</dt><dd>{(doc.size_bytes / 1024).toLocaleString("ru", {maximumFractionDigits: 0})} КБ</dd></div>
      </dl>
      {doc.error && <ErrorNote error={doc.error}/>}
      {(doc.status === "uploaded" || doc.status === "processing") && <p className="notice" role="status">Идёт подготовка документа к поиску…</p>}
      <div className="actions doc-actions">{doc.status === "ready" && <>
        <a className="primary" href={"#search/" + encodeURIComponent(id)}>Задать вопрос →</a>
        <a className="secondary" href={pdfUrl(id)} target="_blank" rel="noreferrer">Открыть PDF ↗</a></>}
        <button className="plain danger" onClick={() => setConfirm(true)}>Удалить документ</button>
      </div>
      {confirm && <div className="notice"><strong>Удалить статью и её фрагменты?</strong><div className="actions">
        <button className="secondary danger" onClick={remove} disabled={deleting}>{deleting ? "Удаляем…" : "Да, удалить"}</button>
        <button className="plain" onClick={() => setConfirm(false)} disabled={deleting}>Отмена</button></div></div>}
      {doc.status === "ready" && <section><div className="section-heading"><h2>Фрагменты документа</h2></div>
        {loading ? <p role="status">Загружаем фрагменты…</p> : <ol className="hits">{items.map((c, i) => <li key={c.id}>
          <div className="chunk-label"><span>Фрагмент {offset + i + 1}</span><a href={pdfUrl(id, c.page)} target="_blank" rel="noreferrer">Стр. {c.page} ↗</a></div>
          <p>{c.text}</p></li>)}</ol>}
        <div className="actions">{offset > 0 && <button className="secondary" disabled={loading} onClick={() => setOffset(offset - 10)}>← Предыдущие</button>}
        {more && <button className="secondary" disabled={loading} onClick={() => setOffset(offset + 10)}>Следующие →</button>}</div>
      </section>}
    </>}
  </>
}
