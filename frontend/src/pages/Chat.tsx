import { useQuery } from "@tanstack/react-query";
import { Copy, Square } from "lucide-react";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, ApiError, streamChat } from "../api/client";
import { AudioPlayer } from "../components/AudioPlayer";
import { MarkdownView } from "../components/MarkdownView";
import { Sources } from "../components/Sources";
import { costCaption, formatNumber, formatWhen } from "../lib/format";
import type { ChatResponse, ConversationMessage, ConversationSummary, Source, SpeechPayload } from "../types";

type Bubble = {
  id: string;
  role: "user" | "assistant";
  content: string;
  created_at?: string;
  sources?: Source[];
  demo_mode?: boolean;
  provider_name?: string | null;
  model_name?: string | null;
  usage?: ChatResponse["usage"];
  latency_ms?: number | null;
  retrieval_notice?: string | null;
  used_fallback?: boolean;
  audioSrc?: string | null;
  audioNote?: string | null;
};

export function ChatPage() {
  const { conversationId } = useParams();
  const navigate = useNavigate();
  const [activeId, setActiveId] = useState<string | undefined>(conversationId);
  const [messages, setMessages] = useState<Bubble[]>([]);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const threadRef = useRef<HTMLDivElement>(null);
  const conversations = useQuery({ queryKey: ["conversations"], queryFn: () => api<ConversationSummary[]>("/conversations") });

  useEffect(() => {
    setActiveId(conversationId);
    if (!conversationId) {
      setMessages([]);
      return;
    }
    void api<{ messages: ConversationMessage[] }>(`/conversations/${conversationId}`).then((row) => {
      setMessages(row.messages.filter((item) => item.role === "user" || item.role === "assistant").map((item) => ({
        id: item.id,
        role: item.role as "user" | "assistant",
        content: item.content,
        created_at: item.created_at,
        sources: item.sources,
        demo_mode: item.demo_mode,
        provider_name: item.provider_name,
        model_name: item.model_name,
        latency_ms: item.latency_ms,
        used_fallback: item.used_fallback,
        usage: {
          input_tokens: item.input_tokens,
          output_tokens: item.output_tokens,
          estimated_cost_usd: item.estimated_cost_usd,
          cost_basis: item.cost_basis,
        },
      })));
    });
  }, [conversationId]);

  useLayoutEffect(() => {
    const thread = threadRef.current;
    if (!thread) return;
    thread.scrollTop = thread.scrollHeight;
  }, [messages, busy, error]);

  async function send(text: string, regenerate = false) {
    const question = text.trim();
    if (!question && !regenerate) return;
    setBusy(true);
    setError(null);
    const controller = new AbortController();
    abortRef.current = controller;
    const assistantId = crypto.randomUUID();
    setMessages((current) => {
      const next = regenerate ? current.slice(0, -1) : [...current, { id: crypto.randomUUID(), role: "user" as const, content: question, created_at: new Date().toISOString() }];
      return [...next, { id: assistantId, role: "assistant", content: "" }];
    });
    let streamed = false;
    let finalContent = "";
    let demo = false;
    try {
      await streamChat(
        { message: question, conversation_id: activeId ?? null, use_rag: true, regenerate },
        (event) => {
          if (event.event === "token") {
            streamed = true;
            const piece = String(event.data.text || "");
            finalContent += piece;
            setMessages((current) => current.map((item) => item.id === assistantId ? { ...item, content: item.content + piece } : item));
          }
          if (event.event === "sources") {
            const sources = (event.data.sources as Source[]) || [];
            setMessages((current) => current.map((item) => item.id === assistantId ? { ...item, sources } : item));
          }
          if (event.event === "meta" || event.event === "done") {
            const data = event.data as Partial<ChatResponse> & { conversation_id?: string };
            if (data.conversation_id) setActiveId(data.conversation_id);
            if (event.event === "done" && data.content) finalContent = data.content;
            if (data.demo_mode) demo = true;
            setMessages((current) => current.map((item) => item.id === assistantId ? {
              ...item,
              content: event.event === "done" && data.content ? data.content : (!streamed && data.content ? data.content : item.content),
              demo_mode: Boolean(data.demo_mode ?? item.demo_mode),
              provider_name: (data.provider_name as string | null) ?? item.provider_name,
              model_name: (data.model_name as string | null) ?? item.model_name,
              sources: Array.isArray(data.sources) ? (data.sources as Source[]) : item.sources,
              usage: data.usage || item.usage,
              latency_ms: data.latency_ms ?? item.latency_ms,
              retrieval_notice: event.event === "done" ? (data.retrieval_notice ?? null) : (data.retrieval_notice ?? item.retrieval_notice),
              used_fallback: data.used_fallback ?? item.used_fallback,
            } : item));
          }
          if (event.event === "error") {
            setError(String(event.data.message || "Generation failed."));
          }
        },
        controller.signal,
      );
      if (finalContent.trim() && !demo && !controller.signal.aborted) {
        try {
          const speech = await api<SpeechPayload>("/voice/synthesize", {
            method: "POST",
            body: JSON.stringify({ text: finalContent.slice(0, 4000) }),
          });
          const src = speech.audio_url || null;
          const audioNote = speech.message?.includes("daily limit") ? speech.message : null;
          setMessages((current) => current.map((item) => item.id === assistantId ? { ...item, audioSrc: src, audioNote, content: finalContent } : item));
        } catch (speechError) {
          setError(speechError instanceof ApiError ? speechError.message : "The answer is ready, but speech could not be generated.");
        }
      }
      void conversations.refetch();
    } catch (err) {
      if (!(err instanceof DOMException && err.name === "AbortError")) {
        setError(err instanceof ApiError ? err.message : "The assistant could not answer.");
      }
    } finally {
      setBusy(false);
      setDraft("");
    }
  }

  const last = messages[messages.length - 1];

  return (
    <div className="flex h-full min-h-0 flex-1 bg-white">
      <aside className="flex w-[260px] shrink-0 flex-col border-r border-line bg-[#F7F8FA]">
        <div className="shrink-0 p-3">
          <button className="w-full rounded-lg bg-tide px-3 py-2.5 text-sm font-semibold text-white hover:bg-tideDark" type="button" onClick={() => { setActiveId(undefined); setMessages([]); navigate("/chat"); }}>
            New conversation
          </button>
        </div>
        <div className="custom-scrollbar min-h-0 flex-1 space-y-1 overflow-y-auto px-2 pb-3">
          {(conversations.data ?? []).map((item) => {
            const active = item.id === (conversationId || activeId);
            return (
              <Link key={item.id} to={`/chat/${item.id}`} className={`block rounded-lg px-3 py-2 ${active ? "bg-white font-semibold text-tideDark shadow-card" : "text-ink hover:bg-white"}`}>
                <span className="block truncate text-[13px]">{item.title}</span>
                <span className="text-[11px] text-[#667085]">{formatWhen(item.updated_at)}</span>
              </Link>
            );
          })}
        </div>
      </aside>
      <section className="flex min-h-0 min-w-0 flex-1 flex-col">
        <header className="flex shrink-0 items-center justify-between border-b border-line px-5 py-3">
          <div>
            <p className="text-[11px] font-bold uppercase tracking-[0.08em] text-tide">Healthcare chat</p>
            <p className="text-sm font-semibold text-ink">Training assistant</p>
          </div>
        </header>
        <div ref={threadRef} className="custom-scrollbar min-h-0 flex-1 space-y-4 overflow-y-auto overscroll-contain px-5 py-4">
          {messages.length === 0 && (
            <div className="rounded-2xl bg-mist p-5 text-sm text-[#054F31]">
              Try: “What color is the visitor badge?” Medical questions such as “Explain fever symptoms” get general education from the selected model, not a diagnosis. A CT image cannot be read here; ask about the fictional CT report after it is loaded.
            </div>
          )}
          {messages.map((message) => (
            <article key={message.id} className={message.role === "user" ? "ml-auto max-w-3xl rounded-2xl bg-tide px-4 py-3 text-white" : "max-w-3xl rounded-2xl border border-line bg-[#F8F9FC] px-4 py-3"}>
              <div className="mb-1 flex items-center justify-between gap-3 text-xs opacity-70">
                <span>{message.role === "user" ? "You" : message.demo_mode ? "Demo notice" : [message.provider_name, message.model_name].filter(Boolean).join(" · ") || "Assistant"}</span>
                <span>{formatWhen(message.created_at)}</span>
              </div>
              {message.role === "assistant" ? <MarkdownView content={message.content || (busy ? "Thinking…" : "")} /> : <p className="whitespace-pre-wrap">{message.content}</p>}
              {message.role === "assistant" && (
                <>
                  <Sources sources={message.sources || []} notice={message.retrieval_notice} />
                  <div className="mt-3 flex flex-wrap items-center gap-3 text-xs text-slate-500">
                    <span>{formatNumber(message.usage?.input_tokens ?? null)} in / {formatNumber(message.usage?.output_tokens ?? null)} out</span>
                    <span>{message.latency_ms ? `${message.latency_ms} ms` : "Latency not reported"}</span>
                    {message.used_fallback && <span>Answered by the fallback provider</span>}
                    <button type="button" className="inline-flex items-center gap-1 text-tide" onClick={() => void navigator.clipboard.writeText(message.content)}>
                      <Copy size={14} /> Copy
                    </button>
                  </div>
                  {message.usage && <p className="mt-1 text-xs text-slate-500">{costCaption(message.usage.cost_basis)}</p>}
                  {message.audioSrc && (
                    <div className="mt-3">
                      <AudioPlayer src={message.audioSrc} autoPlay />
                      {message.audioNote && <p className="mt-2 text-xs text-slate-500">{message.audioNote}</p>}
                    </div>
                  )}
                </>
              )}
            </article>
          ))}
        </div>
        <div className="shrink-0 border-t border-line bg-white px-5 py-3">
          {error && <p className="mb-2 text-sm text-clay">{error}</p>}
          <div className="flex items-end gap-2">
            <textarea className="max-h-32 min-h-12 flex-1 resize-none rounded-xl border border-line px-3 py-2 text-sm outline-none focus:border-tide" value={draft} placeholder="Ask about the indexed fictional documents" onChange={(event) => setDraft(event.target.value)} />
            {busy ? (
              <button className="rounded-xl border border-line px-4 py-3" type="button" onClick={() => abortRef.current?.abort()} aria-label="Stop"><Square size={16} /></button>
            ) : (
              <button className="rounded-xl bg-tide px-4 py-3 text-sm font-semibold text-white hover:bg-tideDark" type="button" onClick={() => void send(draft)}>Send</button>
            )}
          </div>
          {last?.role === "assistant" && !busy && (
            <button className="mt-2 text-sm font-semibold text-tide" type="button" onClick={() => void send(messages.filter((item) => item.role === "user").at(-1)?.content || "", true)}>
              Regenerate response
            </button>
          )}
        </div>
      </section>
    </div>
  );
}
