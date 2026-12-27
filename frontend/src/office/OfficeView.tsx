import type { Agent } from "../lib/officeApi";
import GatherOffice from "./gather/GatherOffice";

interface OfficeViewProps {
  agents: Agent[];
  selectedAgentId: string | null;
  onSelectAgent: (agentId: string) => void;
}

export default function OfficeView({
  agents,
  selectedAgentId,
  onSelectAgent,
}: OfficeViewProps) {
  return (
    <GatherOffice
      agents={agents}
      selectedAgentId={selectedAgentId}
      onSelectAgent={onSelectAgent}
      rightSlot={
        <span className="rounded-lg bg-gather-accent px-2.5 py-1 text-[11px] font-bold text-white shadow">
          2D
        </span>
      }
    />
  );
}
