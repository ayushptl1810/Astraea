import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "Incident View | Astraea",
  description: "The live incident map and evidence chain, in one place.",
};

export default function IncidentsPage() {
  return (
    <main className="placeholder-page">
      <p className="section-label">INCIDENT VIEW</p>
      <h1>The living globe is on its way.</h1>
      <p>
        This is where the detection, attribution, forecast, and response
        pipeline comes together on a map. Check back soon.
      </p>
    </main>
  );
}
