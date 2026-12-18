import { useEffect, useState } from "react";
import { api } from "./api";
import ChatPage from "./pages/ChatPage";
import KnowledgePage from "./pages/KnowledgePage";
import type { HealthComponent } from "./types";

function usePage(): string {
  const parse = () => window.location.hash.replace(/^#\/?/, "") || "chat";
  const [page, setPage] = useState(parse);
  useEffect(() => {
    const on = () => setPage(parse());
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return page;
}

function ModelStatus() {
  const [state, setState] = useState<{ cls: string; text: string; title: string }>({ cls: "", text: "Checking…", title: "" });
  useEffect(() => {
    const check = () => api.get<{ components: HealthComponent[] }>("/health").then((h) => {
      const model = h.components.find((c) => c.name === "chat_model");
      const ollama = h.components.find((c) => c.name === "ollama");
      if (ollama?.status !== "ok") setState({ cls: "s-bad", text: "Ollama not running", title: ollama?.detail ?? "" });
      else if (model?.status !== "ok") setState({ cls: "s-bad", text: "Model missing", title: model?.detail ?? "" });
      else setState({ cls: "s-ok", text: model.detail.replace(" installed", ""), title: "Local model ready" });
    }).catch(() => setState({ cls: "s-bad", text: "API offline", title: "Start the backend: start.cmd" }));
    check();
    const t = setInterval(check, 60_000);
    return () => clearInterval(t);
  }, []);
  return <a href="#/knowledge" className={`status ${state.cls}`} title={state.title}><span className="dot" />{state.text}</a>;
}

export default function App() {
  const page = usePage();
  return (
    <div className="app">
      <header className="topbar">
        <span className="brand">Denial Management Chatbot</span>
        <nav aria-label="Main">
          <a href="#/chat" aria-current={page === "chat" ? "page" : undefined}>Chat</a>
          <a href="#/knowledge" aria-current={page === "knowledge" ? "page" : undefined}>Knowledge</a>
        </nav>
        <span className="spacer" />
        <ModelStatus />
      </header>
      <main id="main" className="main">{page === "knowledge" ? <KnowledgePage /> : <ChatPage />}</main>
    </div>
  );
}
