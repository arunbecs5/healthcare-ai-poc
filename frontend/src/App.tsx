import { useQuery } from "@tanstack/react-query";
import { useEffect } from "react";
import { Navigate, Outlet, Route, Routes } from "react-router-dom";
import { api } from "./api/client";
import { Shell } from "./components/Shell";
import { ChatPage } from "./pages/Chat";
import { ConsultationHomePage, ConsultationInterviewPage, ConsultationSummaryPage } from "./pages/Consultation";
import { DashboardPage } from "./pages/Dashboard";
import { DocumentDetailPage } from "./pages/DocumentDetail";
import { HistoryPage } from "./pages/History";
import { IndexingPage } from "./pages/Indexing";
import { KnowledgePage } from "./pages/Knowledge";
import { Login } from "./pages/Login";
import { ProviderFormPage } from "./pages/ProviderForm";
import { ProvidersPage } from "./pages/Providers";
import { SettingsPage } from "./pages/Settings";
import { SimulationHomePage, SimulationSessionPage } from "./pages/Simulation";
import { UploadPage } from "./pages/Upload";
import { UsagePage } from "./pages/Usage";
import { VoicePage } from "./pages/Voice";
import { useSession } from "./stores/session";
import type { User } from "./types";

function Layout() {
  const setUser = useSession((state) => state.setUser);
  const me = useQuery({ queryKey: ["me"], queryFn: () => api<User>("/auth/me") });
  useEffect(() => {
    setUser(me.data ?? null);
  }, [me.data, setUser]);
  if (me.isLoading) {
    return <div className="p-10 text-ink">Loading the training environment…</div>;
  }
  if (me.isError || !me.data) {
    return <Login onSuccess={() => void me.refetch()} />;
  }
  return (
    <Shell>
      <Outlet />
    </Shell>
  );
}

export default function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route path="/" element={<DashboardPage />} />
        <Route path="/chat" element={<ChatPage />} />
        <Route path="/chat/:conversationId" element={<ChatPage />} />
        <Route path="/voice" element={<VoicePage />} />
        <Route path="/consultation" element={<ConsultationHomePage />} />
        <Route path="/consultation/:consultationId" element={<ConsultationInterviewPage />} />
        <Route path="/consultation/:consultationId/summary" element={<ConsultationSummaryPage />} />
        <Route path="/simulation" element={<SimulationHomePage />} />
        <Route path="/simulation/:sessionId" element={<SimulationSessionPage />} />
        <Route path="/conversations" element={<HistoryPage />} />
        <Route path="/conversations/:conversationId" element={<HistoryPage />} />
        <Route path="/knowledge" element={<KnowledgePage />} />
        <Route path="/knowledge/upload" element={<UploadPage />} />
        <Route path="/knowledge/indexing" element={<IndexingPage />} />
        <Route path="/knowledge/:documentId" element={<DocumentDetailPage />} />
        <Route path="/providers" element={<ProvidersPage />} />
        <Route path="/providers/new" element={<ProviderFormPage />} />
        <Route path="/providers/:providerId" element={<ProviderFormPage />} />
        <Route path="/usage" element={<UsagePage />} />
        <Route path="/settings" element={<SettingsPage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}
