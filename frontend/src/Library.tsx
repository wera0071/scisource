import { useRef, useState } from "react"
import { api, DocumentRecord, message } from "./api"
import { ErrorNote, JournalArt, Languages, Status } from "./Shared"

type Props = { docs: DocumentRecord[]; loading: boolean; unavailable: boolean; refresh: () => void }

export function Library({ docs, loading, unavailable, refresh }: Props) {
  const fileInput = useRef<HTMLInputElement>(null)
  const [busy, setBusy] = useState("")
  const [error, setError] = useState("")
  const [filter, setFilter] = useState("")
  const [notice, setNotice] = useState("")
  async function upload(files: FileList | null) {
    if (!files?.length) return
    const failures: string[] = []
    const selected = Array.from(files)
    setError(""); setNotice("")
    for (const [index, file] of selected.entries()) {
      setBusy(`Загрузка ${index + 1} из ${selected.length}…`)
      try {
        const body = new FormData()
        body.append("file", file)
        await api("/documents", { method: "POST", body })
      } catch (e) { failures.push(`${file.name} — ${message(e)}`) }
    }
    setBusy(""); setError(failures.join("\n")); refresh()
    if (selected.length > failures.length) setNotice(`Принято файлов: ${selected.length - failures.length}.`)
    if (fileInput.current) fileInput.current.value = ""
  }
  async function demo() {
    setBusy("Добавление коллекции…"); setError(""); setNotice("")
    try {
      const data = await api<{ documents: DocumentRecord[] }>("/demo", { method: "POST" })
      setNotice(`Демонстрационная коллекция доступна в библиотеке. Документов: ${data.documents.length}.`)
    } catch (e) { setError(message(e)) }
    finally { setBusy(""); refresh() }
  }
  const visible = docs.filter(d => (d.title + " " + d.original_name).toLocaleLowerCase().includes(filter.toLocaleLowerCase().trim()))
  return <>
    <div className="page-heading"><div><h1>Библиотека статей</h1>
      <p>Ваши научные публикации для поиска и ответов с источниками.</p></div>
      <input ref={fileInput} type="file" aria-label="PDF-файлы" accept="application/pdf,.pdf" multiple hidden onChange={e => void upload(e.target.files)}/>
      <button className="primary" disabled={!!busy} onClick={() => fileInput.current?.click()}><span aria-hidden="true">＋</span> Добавить PDF</button>
    </div>
    <section className="demo-card">
      <div className="demo-copy"><h2>Демонстрационная коллекция</h2>
      <p>Открытые статьи из Journal of Open Source Software. Добавьте их, чтобы попробовать поиск по публикациям.</p>
      <button className="light" onClick={demo} disabled={!!busy}>Загрузить коллекцию <span aria-hidden="true">↗</span></button></div>
      <JournalArt/>
    </section>
    <ErrorNote error={error}/>
    {(busy || notice) && <p className="notice" role="status">{busy || notice}</p>}
    <section><div className="section-heading"><h2>Документы <span className="count">{docs.length}</span></h2>
      {docs.length > 0 && <input type="search" aria-label="Фильтр по названию" placeholder="Найти по названию" value={filter} onChange={e => setFilter(e.target.value)}/>}
    </div>
    {unavailable && !docs.length ? <p>Список документов недоступен.</p> : loading && !docs.length ? <p role="status">Загружаем библиотеку…</p> :
      !visible.length ? <div className="empty"><h3>{docs.length ? "Совпадений нет" : "Здесь появятся ваши статьи"}</h3>
        <p>{docs.length ? "Попробуйте другое название." : "Добавьте PDF с текстовым слоем или загрузите демонстрационную коллекцию."}</p></div> :
      <ul className="documents">{visible.map(doc => <li key={doc.id}>
        <a className="doc-row" href={"#document/" + encodeURIComponent(doc.id)}>
          <span className="pdf-icon" aria-hidden="true">PDF</span>
          <div className="doc-name"><h3>{doc.title}</h3><span>{doc.page_count ? `${doc.page_count} стр. · ` : ""}<Languages code={doc.language}/></span></div>
          <Status value={doc.status}/><span className="row-arrow" aria-hidden="true">→</span>
        </a></li>)}</ul>}
    </section>
  </>
}
