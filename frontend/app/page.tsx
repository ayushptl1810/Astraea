import { CapabilitySection } from "@/components/CapabilitySection";
import { ClosingSection } from "@/components/ClosingSection";
import { Hero } from "@/components/Hero";
import { UspSection } from "@/components/UspSection";

export default function Home() {
  return (
    <main className="landing-page">
      <Hero />
      <section className="story-shell">
        <CapabilitySection />
        <UspSection />
        <ClosingSection />
      </section>
    </main>
  );
}
