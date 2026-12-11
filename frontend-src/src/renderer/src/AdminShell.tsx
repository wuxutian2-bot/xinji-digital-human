import { AppNavRail } from "./components/layout/AppNavRail";
import { AdminPage } from "./pages/AdminPage";

export default function AdminShell(): JSX.Element {
  return (
    <div className="xp-root">
      <AppNavRail />
      <main className="xp-pages">
        <AdminPage />
      </main>
    </div>
  );
}
