import { useEffect, useState } from "react"
import { createRoot } from "react-dom/client"
import { allDocuments, DocumentRecord, message } from "./api"
import { Library } from "./Library"
import { DocumentView } from "./DocumentView"
import { Search } from "./Search"
import { ErrorNote, Mark } from "./Shared"
import "./style.css"

function App() {
  const [route, setRoute] = useState(location.hash.slice(1))
  const [docs, setDocs] = useState<DocumentRecord[]>([])
  const [error, setError] = useState("")
  const [loading, setLoading] = useState(true)
  const [revision, setRevision] = useState(0)
  const refresh = () => setRevision(n => n + 1)
  useEffect(() => {
    const navigate = () => { setRoute(location.hash.slice(1)); window.scrollTo(0, 0) }
    window.addEventListener("hashchange", navigate)
    return () => window.removeEventListener("hashchange", navigate)
  }, [])
  useEffect(() => {
    const controller = new AbortController()
    let timer: ReturnType<typeof setTimeout>
    async function load() {
      try {
        const items = await allDocuments(controller.signal)
        if (controller.signal.aborted) return
        setDocs(items); setError("")
        if (items.some(d => ["uploaded", "processing"].includes(d.status))) timer = setTimeout(load, 1500)
      } catch (e) { if (!controller.signal.aborted) setError(message(e)) }
      finally { if (!controller.signal.aborted) setLoading(false) }
    }
    void load()
    return () => {controller.abort(); clearTimeout(timer)}
  }, [revision, route])
  const [section, id = ""] = route.split("/")
  const isSearch = section === "search"
  return <>
    <header><div className="header-inner">
      <a className="brand" href="#library" aria-label="SciSource — библиотека"><Mark/>SciSource</a>
      <nav aria-label="Основная навигация">
        <a href="#library" aria-current={!isSearch ? "page" : undefined}>Библиотека</a>
        <a href="#search" aria-current={isSearch ? "page" : undefined}>Поиск</a>
      </nav>
    </div></header>
    <main>
      {error && <div><ErrorNote error={error}/><button className="secondary" onClick={refresh}>Обновить библиотеку</button></div>}
      {isSearch ? <Search key={id} docs={docs} initialDocument={id}/> : section === "document" && id ?
        <DocumentView key={id} id={id} refresh={refresh}/> :
        <Library docs={docs} loading={loading} unavailable={!!error} refresh={refresh}/>}
    </main>
  </>
}

createRoot(document.getElementById("root")!).render(<App />)
