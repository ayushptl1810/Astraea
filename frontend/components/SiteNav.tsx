import Link from "next/link";

export function SiteNav() {
  return (
    <header className="site-nav">
      <Link className="site-nav-brand" href="/">
        Astraea
      </Link>

      <nav className="site-nav-links" aria-label="Primary navigation">
        <a href="/#capability">How it works</a>
        <a href="/#evidence">Evidence chain</a>
        <Link className="site-nav-cta" href="/incidents">
          Incident view
        </Link>
      </nav>
    </header>
  );
}
