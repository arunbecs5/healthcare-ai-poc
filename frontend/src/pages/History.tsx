import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";
import { api } from "../api/client";
import { MarkdownView } from "../components/MarkdownView";
import { Sources } from "../components/Sources";
import { formatWhen } from "../lib/format";
import type { ConversationMessage, ConversationSummary } from "../types";

export function HistoryPage() {
  const { conversationId } = useParams();
  const queryClient = useQueryClient();
  const conversations = useQuery({ queryKey: ["conversations"], queryFn: () => api<ConversationSummary[]>("/conversations") });
  const detail = useQuery({
    queryKey: ["conversation", conversationId],
    queryFn: () => api<{ title: string; messages: ConversationMessage[] }>(`/conversations/${conversationId}`),
    enabled: Boolean(conversationId),
  });
  const remove = useMutation({
    mutationFn: (id: string) => api(`/conversations/${id}`, { method: "DELETE" }),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["conversations"] }),
  });

  return (
    <div className="grid gap-4 lg:grid-cols-[280px_1fr]">
      <div className="space-y-2">
        <h1 className="font-display text-3xl">Conversation history</h1>
        {(conversations.data ?? []).map((item) => (
          <div key={item.id} className="rounded-2xl border border-line bg-white p-3">
            <Link to={`/conversations/${item.id}`} className="font-semibold">{item.title}</Link>
            <p className="text-xs text-slate-500">{item.channel} · {formatWhen(item.updated_at)}</p>
            <div className="mt-2 flex gap-3 text-sm">
              <Link className="text-tide" to={`/chat/${item.id}`}>Continue</Link>
              <button className="text-clay" type="button" onClick={() => remove.mutate(item.id)}>Delete</button>
            </div>
          </div>
        ))}
      </div>
      <section className="space-y-3">
        {detail.data?.messages.map((message) => (
          <article key={message.id} className="rounded-2xl border border-line bg-white p-4">
            <p className="text-xs text-slate-500">{message.role} · {formatWhen(message.created_at)} {message.demo_mode ? "· demo mode" : ""}</p>
            {message.role === "assistant" ? <MarkdownView content={message.content} /> : <p className="whitespace-pre-wrap">{message.content}</p>}
            <Sources sources={message.sources || []} />
          </article>
        ))}
      </section>
    </div>
  );
}
