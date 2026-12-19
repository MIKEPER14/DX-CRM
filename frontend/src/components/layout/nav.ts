import {
  Activity,
  BarChart3,
  Bell,
  Bot,
  Briefcase,
  Building2,
  CalendarDays,
  CheckSquare,
  ClipboardList,
  Cog,
  Columns3,
  Contact,
  FileText,
  Gauge,
  Globe,
  Inbox,
  KeyRound,
  LayoutDashboard,
  Link2,
  ListChecks,
  Mail,
  Megaphone,
  MessageCircle,
  MousePointerClick,
  Plug,
  Repeat,
  Search,
  ShieldCheck,
  ShoppingCart,
  Sparkles,
  Star,
  Target,
  GitCompare,
  Coins,
  TrendingUp,
  UserRound,
  Users,
  Webhook,
  Workflow,
  type LucideIcon,
} from "lucide-react";

export interface NavItem {
  label: string;
  to: string;
  icon: LucideIcon;
  phase?: number; // definido = módulo ainda não disponível
  adminOnly?: boolean;
  superOnly?: boolean;
}
export interface NavSection {
  title: string;
  items: NavItem[];
}

export const NAV: NavSection[] = [
  {
    title: "Visão geral",
    items: [
      { label: "Dashboard", to: "/", icon: LayoutDashboard },
      { label: "Centro de notificações", to: "/m/notificacoes", icon: Bell, phase: 8 },
      { label: "Calendário", to: "/calendario", icon: CalendarDays },
    ],
  },
  {
    title: "CRM",
    items: [
      { label: "Leads", to: "/leads", icon: UserRound },
      { label: "Contactos", to: "/contactos", icon: Contact },
      { label: "Empresas", to: "/empresas", icon: Building2 },
      { label: "Funil Comercial", to: "/funil", icon: Columns3 },
      { label: "Oportunidades", to: "/oportunidades", icon: Briefcase },
      { label: "Propostas", to: "/propostas", icon: FileText },
      { label: "Vendas", to: "/vendas", icon: ShoppingCart },
      { label: "Tarefas", to: "/tarefas", icon: CheckSquare },
    ],
  },
  {
    title: "Comunicações",
    items: [
      { label: "Caixa de Entrada", to: "/m/caixa-entrada", icon: Inbox, phase: 6 },
      { label: "WhatsApp", to: "/m/whatsapp", icon: MessageCircle, phase: 6 },
      { label: "Email", to: "/m/email", icon: Mail, phase: 6 },
      { label: "Histórico de Comunicações", to: "/m/historico-comunicacoes", icon: Activity, phase: 6 },
    ],
  },
  {
    title: "Marketing digital",
    items: [
      { label: "Formulários", to: "/formularios", icon: ClipboardList, adminOnly: true },
      { label: "Tracking e UTMs", to: "/tracking", icon: MousePointerClick, adminOnly: true },
      { label: "Conversões offline", to: "/conversoes", icon: Repeat, adminOnly: true },
      { label: "Marketing Overview", to: "/m/marketing", icon: Megaphone, phase: 5 },
      { label: "Google Analytics", to: "/m/google-analytics", icon: BarChart3, phase: 5 },
      { label: "Google Ads", to: "/m/google-ads", icon: Target, phase: 5 },
      { label: "Meta Ads", to: "/m/meta-ads", icon: Target, phase: 5 },
      { label: "Search Console", to: "/m/search-console", icon: Search, phase: 5 },
      { label: "Google Business Profile", to: "/m/google-business", icon: Star, phase: 5 },
      { label: "Newsletters", to: "/m/newsletters", icon: Mail, phase: 7 },
      { label: "SEO", to: "/m/seo", icon: Globe, phase: 5 },
    ],
  },
  {
    title: "Inteligência Artificial",
    items: [
      { label: "Rafael IA", to: "/rafael", icon: Bot },
      { label: "Agentes Virtuais", to: "/m/agentes", icon: Bot, phase: 9 },
      { label: "Base de Conhecimento", to: "/m/base-conhecimento", icon: FileText, phase: 9 },
      { label: "Lead Scoring", to: "/m/lead-scoring", icon: Gauge, phase: 9 },
      { label: "Insights de IA", to: "/m/insights", icon: Sparkles, phase: 9 },
    ],
  },
  {
    title: "Automações",
    items: [
      { label: "Webhooks", to: "/webhooks", icon: Webhook, adminOnly: true },
      { label: "Workflows", to: "/m/workflows", icon: Workflow, phase: 8 },
      { label: "Follow-ups", to: "/m/follow-ups", icon: ListChecks, phase: 8 },
    ],
  },
  {
    title: "Business Intelligence",
    items: [
      { label: "Relatórios", to: "/relatorios", icon: FileText },
      { label: "Comparação de períodos", to: "/comparacao", icon: GitCompare },
      { label: "Objetivos", to: "/objetivos", icon: Target },
      { label: "Rentabilidade", to: "/rentabilidade", icon: Coins },
      { label: "Monitorização de KPI", to: "/m/kpi", icon: TrendingUp, phase: 9 },
    ],
  },
  {
    title: "Administração",
    items: [
      { label: "Clientes", to: "/admin/clientes", icon: Building2, adminOnly: true },
      { label: "Utilizadores", to: "/admin/utilizadores", icon: Users, adminOnly: true },
      { label: "Integrações", to: "/integracoes", icon: Plug },
      { label: "Auditoria e Segurança", to: "/admin/auditoria", icon: ShieldCheck, adminOnly: true },
      { label: "Configurações", to: "/configuracoes", icon: Cog },
      { label: "Permissões", to: "/m/permissoes", icon: KeyRound, phase: 10 },
      { label: "Campos personalizados", to: "/admin/campos", icon: Link2 },
    ],
  },
];

export const PLANNED: Record<string, { label: string; phase: number }> = Object.fromEntries(
  NAV.flatMap((s) => s.items)
    .filter((i) => i.phase)
    .map((i) => [i.to.replace("/m/", ""), { label: i.label, phase: i.phase! }]),
);
