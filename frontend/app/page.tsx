import { CapabilitySection } from "@/components/CapabilitySection";
import { CinematicSequence } from "@/components/CinematicSequence";
import { ClosingSection } from "@/components/ClosingSection";
import { EvidenceSection } from "@/components/EvidenceSection";

export default function Home() {
  return (
    <main className="landing-page">
      <CinematicSequence />
      <section className="story-shell">
        <CapabilitySection />
        <EvidenceSection />
        <ClosingSection />
      </section>
    </main>
  );
}
