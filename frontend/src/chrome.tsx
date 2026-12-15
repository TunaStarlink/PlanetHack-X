export function homeHref(): string {
  return import.meta.env.BASE_URL;
}

export function SiteLinks() {
  const base = import.meta.env.BASE_URL;
  return (
    <footer className="relative z-10 px-4 py-3 font-mono text-[0.68rem] tracking-[0.18em] uppercase text-muted flex gap-4">
      <a className="hover:text-text" href={`${base}privacy`}>
        Privacy
      </a>
      <a className="hover:text-text" href={`${base}terms`}>
        Terms
      </a>
    </footer>
  );
}
