import type { Metadata } from "next";
import { OperationsDashboard } from "@/components/OperationsDashboard";

export const metadata: Metadata = {
  title: "Operations Dashboard | AgentCore",
};

export default function OperationsPage() {
  return <OperationsDashboard />;
}
