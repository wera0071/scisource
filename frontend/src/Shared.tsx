import type { DocumentRecord } from "./api"

export function Mark() {
  return <span aria-hidden="true" className="mark"><i/><i/><i/></span>
}

export function Status({ value }: { value: DocumentRecord["status"] }) {
  const names = {ready: "В поиске", failed: "Ошибка", processing: "Обработка", uploaded: "В очереди"}
  return <span className={`status ${value}`}>{names[value]}</span>
}

export function Languages({ code }: { code: string | null }) {
  return <>{code === "ru" ? "Русский" : code === "en" ? "Английский" : "Не определён"}</>
}
export function ErrorNote({ error }: { error: string }) {
  return error ? <p className="notice error" role="alert">{error}</p> : null
}
export function JournalArt() {
  return <div className="journal-art" aria-hidden="true">
    <div className="cover back-cover"><span/><i/></div>
    <div className="cover front-cover"><b>Journal</b><div className="orbits"/><i/></div>
  </div>
}
