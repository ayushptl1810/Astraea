import Image from "next/image";
import Link from "next/link";

export function SiteNav() {
  return (
    <header className="site-nav">
      <Link className="site-nav-brand" href="/">
        <Image src="/media/logo.png" alt="" width={44} height={44} className="site-nav-logo" priority />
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
