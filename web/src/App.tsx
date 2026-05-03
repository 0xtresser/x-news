import { Navigate, Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { BatchPage } from "./pages/BatchPage";
import { DashboardPage } from "./pages/DashboardPage";
import { DraftsPage } from "./pages/DraftsPage";
import { EventsPage } from "./pages/EventsPage";
import { KolsPage } from "./pages/KolsPage";
import { ListsPage } from "./pages/ListsPage";
import { SettingsPage } from "./pages/SettingsPage";
import { TopicsPage } from "./pages/TopicsPage";
import { TweetsPage } from "./pages/TweetsPage";

function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route path="/" element={<DashboardPage />} />
        <Route path="/events" element={<EventsPage />} />
        <Route path="/tweets" element={<TweetsPage />} />
        <Route path="/kols" element={<KolsPage />} />
        <Route path="/drafts" element={<DraftsPage />} />
        <Route path="/topics" element={<TopicsPage />} />
        <Route path="/lists" element={<ListsPage />} />
        <Route path="/batch" element={<BatchPage />} />
        <Route path="/settings" element={<SettingsPage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}

export default App;
