import Image from "next/image";

export function ClosingSection() {
  return (
    <section className="closing-section" aria-labelledby="closing-heading">
      <div className="closing-panel">
        <Image
          src="https://images.unsplash.com/photo-1446776811953-b23d57bd21aa?auto=format&fit=crop&w=1600&q=80"
          alt="Earth's oceans and clouds seen from space"
          fill
          sizes="(max-width: 1240px) 100vw, 1240px"
          className="closing-image"
        />
        <div className="closing-scrim" aria-hidden="true" />

        <div className="closing-content">
          <h2 id="closing-heading">See the chain on a living globe.</h2>
          <p>
            The homepage starts the question. The incident view lets you
            follow it across the map, frame by frame.
          </p>
          <a className="closing-cta" href="/incidents">
            Open incident view
          </a>
        </div>
      </div>
    </section>
  );
}
