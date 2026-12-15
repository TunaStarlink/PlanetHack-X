import { homeHref, SiteLinks } from "./chrome";

const COPY = {
  privacy: {
    title: "Privacy",
    body: "PlanetHack-X stores the X account you connect: user id, handle, display name, avatar, and the OAuth tokens for that account. Tokens are encrypted on the server. The app never asks for your X password. Disconnect revokes the token with X and deletes this data.",
  },
  terms: {
    title: "Terms",
    body: "A post goes out only when you press the button for it, or send the broadcaster-only chat command. PlanetHack-X does not post on a schedule, and it does not reply, like, or follow. You are responsible for what you post.",
  },
} as const;

export function Legal({ page }: { page: "privacy" | "terms" }) {
  const copy = COPY[page];
  return (
    <div className="relative min-h-full flex flex-col">
      <div className="vignette" />
      <main className="relative z-10 flex-1 px-4 py-10 max-w-xl mx-auto w-full">
        <a href={homeHref()} className="font-mono text-[0.68rem] tracking-[0.22em] uppercase text-accent">
          PlanetHack-X
        </a>
        <h1 className="mt-4 text-3xl">{copy.title}</h1>
        <p className="mt-4 text-muted leading-relaxed">{copy.body}</p>
      </main>
      <SiteLinks />
    </div>
  );
}
