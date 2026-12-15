import { useState } from "react";

import { api } from "./api";
import { SiteLinks } from "./chrome";

function signInError(code: string): string {
  if (code === "denied") return "Sign-in was cancelled.";
  if (code === "token") return "X did not finish sign-in. Try again.";
  return "Sign-in failed. Try again.";
}

export function Login({ banner = "" }: { banner?: string }) {
  const [queryError] = useState(() => {
    const code = new URLSearchParams(window.location.search).get("error");
    if (!code) return "";
    const url = new URL(window.location.href);
    url.searchParams.delete("error");
    window.history.replaceState({}, "", url.pathname + url.search + url.hash);
    return signInError(code);
  });
  const message = queryError || banner;

  return (
    <div className="relative min-h-full flex flex-col">
      <div className="vignette" />
      <main className="relative z-10 flex-1 flex items-center justify-center px-4 py-16">
        <div className="w-full max-w-md border border-border bg-panel/80 p-8">
          <p className="font-mono text-[0.68rem] tracking-[0.22em] uppercase text-accent">PlanetHack-X</p>
          <h1 className="mt-3 text-3xl">Connect your X account</h1>
          <p className="mt-3 text-muted">
            Each streamer posts their own clips to their own account. Sign in with the account you want to post from.
          </p>
          {message ? (
            <p className="mt-4 font-mono text-sm text-bad" role="alert">
              {message}
            </p>
          ) : null}
          <a href={api("/auth/x/start")} className="btn-accent mt-8 inline-block">
            Sign in with X
          </a>
        </div>
      </main>
      <SiteLinks />
    </div>
  );
}
