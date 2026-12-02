import { useEffect, useState } from "react"
import { createRoot } from "react-dom/client"

function App() {
  const [status, setStatus] = useState("Проверяем соединение…")
  useEffect(() => {
    fetch("/api/ready").then(response => {
      setStatus(response.ok ? "Сервис готов" : "Сервис недоступен")
    }).catch(() => setStatus("Не удалось подключиться к сервису"))
  }, [])
  return <main><h1>SciSource</h1><p role="status">{status}</p></main>
}

createRoot(document.getElementById("root")!).render(<App />)
