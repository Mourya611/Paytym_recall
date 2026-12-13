import { useEffect, useState } from "react";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query";
import { api } from "./api/client";
import { AppShell } from "./components/AppShell";
import { ErrorState, LoadingState } from "./components/UiPrimitives";
import { AssistantPage } from "./pages/AssistantPage";
import { OverviewPage } from "./pages/OverviewPage";
import { AgreementPage } from "./pages/AgreementPage";
import { PricePage } from "./pages/PricePage";
import { ApprovalsPage } from "./pages/ApprovalsPage";
import { FollowupPage } from "./pages/FollowupPage";
import { NextActionPage } from "./pages/NextActionPage";
import { EvidenceExplorerPage } from "./pages/EvidenceExplorerPage";
import { ReplayLabPage } from "./pages/ReplayLabPage";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 10_000,
      retry: 2,
      refetchOnWindowFocus: false,
    },
  },
});

function WorkspaceRoutes() {
  const [questionId, setQuestionId] = useState<string>("");

  const datasetsQuery = useQuery({
    queryKey: ["datasets"],
    queryFn: api.datasets,
    retry: 2,
  });

  const healthQuery = useQuery({
    queryKey: ["health"],
    queryFn: api.health,
    retry: 2,
  });

  const questionsQuery = useQuery({
    queryKey: ["questions", healthQuery.data?.active_dataset ?? "1000"],
    queryFn: () => api.questions({ limit: 500 }),
    enabled: Boolean(healthQuery.data),
    retry: 2,
  });

  useEffect(() => {
    const activeSize = healthQuery.data?.active_dataset;
    const activeDs = datasetsQuery.data?.find((d) => d.size === activeSize);
    const list = questionsQuery.data ?? [];
    if (!list.length) return;
    const stillExists = list.some((q) => q.id === questionId);
    if (!questionId || !stillExists) {
      const def = activeDs?.default_question_id;
      if (def && list.some((q) => q.id === def)) {
        setQuestionId(def);
      } else {
        setQuestionId(list[0].id);
      }
    }
  }, [datasetsQuery.data, healthQuery.data?.active_dataset, questionsQuery.data, questionId]);

  if (datasetsQuery.isLoading || healthQuery.isLoading || (questionsQuery.isLoading && !questionId)) {
    return (
      <div className="p-8">
        <LoadingState label="Connecting to WorkElate Renewal backend..." />
      </div>
    );
  }

  if (datasetsQuery.isError) {
    return (
      <div className="p-8">
        <ErrorState message={datasetsQuery.error.message} onRetry={() => datasetsQuery.refetch()} />
      </div>
    );
  }

  const activeQuestion = (questionsQuery.data ?? []).find((q) => q.id === questionId);
  const activeTaskId = activeQuestion?.task_id ?? "";

  const activeDataset = (healthQuery.data?.active_dataset === "10000" ? "10000" : "1000") as "1000" | "10000";

  return (
    <AppShell questionId={questionId} onSelectQuestion={setQuestionId}>
      <Routes>
        <Route
          path="/"
          element={
            <AssistantPage
              questionId={questionId}
              datasetSize={activeDataset}
              onSelectQuestion={setQuestionId}
            />
          }
        />
        <Route path="/overview" element={<OverviewPage questionId={questionId} />} />
        <Route path="/agreement" element={<AgreementPage questionId={questionId} />} />
        <Route path="/price" element={<PricePage questionId={questionId} />} />
        <Route path="/approvals" element={<ApprovalsPage questionId={questionId} />} />
        <Route path="/followup" element={<FollowupPage questionId={questionId} />} />
        <Route path="/next-action" element={<NextActionPage questionId={questionId} />} />
        <Route path="/evidence" element={<EvidenceExplorerPage questionId={questionId} />} />
        <Route
          path="/replay"
          element={
            <ReplayLabPage
              questionId={questionId}
              taskId={activeTaskId}
              onSelectQuestion={setQuestionId}
            />
          }
        />
      </Routes>
    </AppShell>
  );
}

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <WorkspaceRoutes />
      </BrowserRouter>
    </QueryClientProvider>
  );
}

export default App;
