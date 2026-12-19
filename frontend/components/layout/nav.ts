export type IconName =
  | "home"
  | "inbox"
  | "target"
  | "building"
  | "briefcase"
  | "workflow"
  | "check"
  | "calendar"
  | "tasks"
  | "bot"
  | "list"
  | "cog";

export interface NavItem {
  href: string;
  label: string;
  icon: IconName;
  roles?: Array<"admin" | "operator" | "viewer">;
}

export const NAV_ITEMS: NavItem[] = [
  { href: "/dashboard", label: "Dashboard", icon: "home" },
  { href: "/inbox", label: "Inbox", icon: "inbox" },
  { href: "/leads", label: "Leads", icon: "target" },
  { href: "/companies", label: "Companies", icon: "building" },
  { href: "/opportunities", label: "Opportunities", icon: "briefcase" },
  { href: "/workflows", label: "Workflows", icon: "workflow" },
  { href: "/approvals", label: "Approvals", icon: "check" },
  { href: "/calendar", label: "Calendar", icon: "calendar" },
  { href: "/tasks", label: "Tasks", icon: "tasks" },
  { href: "/agents", label: "Agents", icon: "bot" },
  { href: "/audit", label: "Audit log", icon: "list" },
  { href: "/settings", label: "Settings", icon: "cog" },
];
