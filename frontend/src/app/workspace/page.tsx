import type { Metadata } from "next";
import { CustomerWorkspace } from "@/components/CustomerWorkspace";

export const metadata: Metadata = {
  title: "Customer Workspace | AgentCore",
  description:
    "Interactive customer demo workspace for testing simulated refund requests, subscription cancellations, policy decisions, and live request timelines.",
};

export default function WorkspacePage() {
  return <CustomerWorkspace />;
}
