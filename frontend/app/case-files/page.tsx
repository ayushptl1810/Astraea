import type { Metadata } from "next";

import { CaseFiles } from "@/components/CaseFiles";

export const metadata: Metadata = {
  title: "Case Files | Astraea",
  description: "Evidence packet, disclosed gaps, ecological priority, response options and repeat offenders for a real incident.",
};

export default function CaseFilesPage() {
  return <CaseFiles />;
}
