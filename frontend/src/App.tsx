import { lazy, Suspense } from "react";
import { Navigate, Route, Routes } from "react-router";
import { AppShell } from "@/components/layout/AppShell";
import { Spinner } from "@/components/ui";
import { useSession } from "@/state/session";
import LoginPage from "@/pages/Login";
const DashboardPage = lazy(() => import("@/pages/Dashboard"));
const LeadsPage = lazy(() => import("@/pages/Leads"));
const ContactsPage = lazy(() => import("@/pages/Contacts"));
const CompaniesPage = lazy(() => import("@/pages/Companies"));
const CustomFieldsPage = lazy(() => import("@/pages/admin/CustomFields"));
const PipelinePage = lazy(() => import("@/pages/Pipeline"));
const OpportunitiesPage = lazy(() => import("@/pages/Opportunities"));
const WebhooksPage = lazy(() => import("@/pages/Webhooks"));
const IntegrationsPage = lazy(() => import("@/pages/Integrations"));
const ClientsPage = lazy(() => import("@/pages/admin/Clients"));
const UsersPage = lazy(() => import("@/pages/admin/Users"));
const AuditPage = lazy(() => import("@/pages/admin/Audit"));
const SettingsPage = lazy(() => import("@/pages/Settings"));
const RafaelPage = lazy(() => import("@/pages/Rafael"));
const InboxPage = lazy(() => import("@/pages/Inbox"));
const ChannelsPage = lazy(() => import("@/pages/Channels"));
const CommunicationsHistoryPage = lazy(() => import("@/pages/CommunicationsHistory"));
const PlannedPage = lazy(() => import("@/pages/Planned"));
const ProposalsPage = lazy(() => import("@/pages/Proposals"));
const FormsPage = lazy(() => import("@/pages/Forms"));
const TrackingPage = lazy(() => import("@/pages/Tracking"));
const ConversionsPage = lazy(() => import("@/pages/Conversions"));
const TasksPage = lazy(() => import("@/pages/Tasks"));
const CalendarPage = lazy(() => import("@/pages/Calendar"));
const SalesPage = lazy(() => import("@/pages/Sales"));
const ReportsPage = lazy(() => import("@/pages/bi/Reports"));
const GoalsPage = lazy(() => import("@/pages/bi/Goals"));
const ComparePage = lazy(() => import("@/pages/bi/Compare"));
const ProfitabilityPage = lazy(() => import("@/pages/bi/Profitability"));
const mk = (name: keyof typeof import("@/pages/Marketing")) => lazy(() => import("@/pages/Marketing").then((m) => ({ default: m[name] })));
const MarketingOverviewPage = mk("MarketingOverviewPage");
const AnalyticsPage = mk("AnalyticsPage");
const GoogleAdsPage = mk("GoogleAdsPage");
const MetaAdsPage = mk("MetaAdsPage");
const SearchConsolePage = mk("SearchConsolePage");
const BusinessProfilePage = mk("BusinessProfilePage");
const SocialPage = mk("SocialPage");

export default function App() {
  const { me, loading } = useSession();
  if (loading)
    return (
      <div className="flex h-full items-center justify-center">
        <Spinner className="h-8 w-8" />
      </div>
    );
  if (!me)
    return (
      <Routes>
        <Route path="*" element={<LoginPage />} />
      </Routes>
    );
  return (
    <AppShell>
      <Suspense fallback={<Spinner />}>
      <Routes>
        <Route path="/" element={<DashboardPage />} />
        <Route path="/leads" element={<LeadsPage />} />
        <Route path="/contactos" element={<ContactsPage />} />
        <Route path="/empresas" element={<CompaniesPage />} />
        <Route path="/admin/campos" element={<CustomFieldsPage />} />
        <Route path="/funil" element={<PipelinePage />} />
        <Route path="/oportunidades" element={<OpportunitiesPage />} />
        <Route path="/propostas" element={<ProposalsPage />} />
        <Route path="/vendas" element={<SalesPage />} />
        <Route path="/tarefas" element={<TasksPage />} />
        <Route path="/calendario" element={<CalendarPage />} />
        <Route path="/relatorios" element={<ReportsPage />} />
        <Route path="/objetivos" element={<GoalsPage />} />
        <Route path="/comparacao" element={<ComparePage />} />
        <Route path="/rentabilidade" element={<ProfitabilityPage />} />
        <Route path="/caixa-entrada" element={<InboxPage />} />
        <Route path="/caixa-entrada/:canal" element={<InboxPage />} />
        <Route path="/historico-comunicacoes" element={<CommunicationsHistoryPage />} />
        <Route path="/canais" element={<ChannelsPage />} />
        <Route path="/webhooks" element={<WebhooksPage />} />
        <Route path="/formularios" element={<FormsPage />} />
        <Route path="/tracking" element={<TrackingPage />} />
        <Route path="/conversoes" element={<ConversionsPage />} />
        <Route path="/rafael" element={<RafaelPage />} />
        <Route path="/integracoes" element={<IntegrationsPage />} />
        <Route path="/marketing" element={<MarketingOverviewPage />} />
        <Route path="/marketing/google-analytics" element={<AnalyticsPage />} />
        <Route path="/marketing/google-ads" element={<GoogleAdsPage />} />
        <Route path="/marketing/meta-ads" element={<MetaAdsPage />} />
        <Route path="/marketing/search-console" element={<SearchConsolePage />} />
        <Route path="/marketing/google-business" element={<BusinessProfilePage />} />
        <Route path="/marketing/redes-sociais" element={<SocialPage />} />
        <Route path="/admin/clientes" element={<ClientsPage />} />
        <Route path="/admin/utilizadores" element={<UsersPage />} />
        <Route path="/admin/auditoria" element={<AuditPage />} />
        <Route path="/configuracoes" element={<SettingsPage />} />
        <Route path="/m/:module" element={<PlannedPage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
      </Suspense>
    </AppShell>
  );
}
