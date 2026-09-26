import type { Metadata } from "next";

import { IncidentWorkbench } from "@/components/IncidentWorkbench";

export const metadata: Metadata = {
  title: "Incident Workbench | Astraea",
  description: "The detection, attribution, forecast, and response chain on one living globe.",
};

export default function IncidentsPage() {
  return <IncidentWorkbench />;
}
