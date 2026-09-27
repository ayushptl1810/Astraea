import Link from "next/link";

export function SiteNav() {
  return (
    <header className="site-nav">
      <Link className="site-nav-brand" href="/">
        Astraea
      </Link>

      <nav className="site-nav-links" aria-label="Primary navigation">
        <Link href="/#capability">How it works</Link>
        <Link href="/#why">Why Astraea</Link>
        <Link href="/case-files">Case files</Link>
        <Link className="site-nav-cta" href="/incidents">
          Incident view
        </Link>
      </nav>
    </header>
  );
}
