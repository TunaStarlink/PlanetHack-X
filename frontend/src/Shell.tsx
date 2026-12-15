import { useState } from "react";

import { api, postAuth, type Me } from "./api";
import { SiteLinks } from "./chrome";

type Tab = "stream" | "posts";

export function Shell({ me, onSignedOut }: { me: Me; onSignedOut: () => void }) {
  const [tab, setTab] = useState<Tab>("stream");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function logout() {
    setBusy(true);
    setError("");
    const res = await postAuth("/auth/logout");
    setBusy(false);
    if (res.ok) onSignedOut();
    else setError("Could not log out.");
  }

  async function disconnect() {
    const ok = window.confirm(
      `Disconnect @${me.username}? This revokes X access and deletes your PlanetHack-X data.`,
    );
    if (!ok) return;
    setBusy(true);
    setError("");
    const res = await postAuth("/auth/disconnect");
    setBusy(false);
    if (res.ok) onSignedOut();
    else setError("X did not revoke access. Your data is still here.");
  }

  return (
    <div className="relative min-h-full flex flex-col">
      <div className="vignette" />
      <header className="relative z-10 border-b border-border px-4 py-3 flex flex-wrap items-center gap-x-6 gap-y-3">
        <a href={import.meta.env.BASE_URL} className="font-mono text-[0.68rem] tracking-[0.22em] uppercase text-accent">
          PlanetHack-X
        </a>
        <nav className="flex gap-2">
          <TabButton current={tab} id="stream" onSelect={setTab}>
            Stream
          </TabButton>
          <TabButton current={tab} id="posts" onSelect={setTab}>
            Posts
          </TabButton>
        </nav>
        <div className="ml-auto flex flex-wrap items-center gap-3">
          <span className="flex items-center gap-2 min-w-0">
            {me.avatar_url ? (
              <img
                src={me.avatar_url}
                alt=""
                referrerPolicy="no-referrer"
                className="h-8 w-8 rounded-full border border-border"
              />
            ) : (
              <span className="h-8 w-8 rounded-full border border-border" />
            )}
            <span className="font-mono text-sm truncate" title={me.display_name}>
              @{me.username}
            </span>
          </span>
          <button type="button" className="btn" onClick={logout} disabled={busy}>
            Log out
          </button>
          <button type="button" className="btn" onClick={disconnect} disabled={busy}>
            Disconnect
          </button>
        </div>
      </header>
      <main className="relative z-10 flex-1 px-4 py-8 max-w-3xl w-full">
        {me.reauth_required ? (
          <p className="mb-4 font-mono text-sm text-warn">
            X needs you to sign in again.{" "}
            <a className="underline" href={api("/auth/x/start")}>
              Sign in with X
            </a>
          </p>
        ) : null}
        {error ? (
          <p className="mb-4 font-mono text-sm text-bad" role="alert">
            {error}
          </p>
        ) : null}
        {tab === "stream" ? (
          <section>
            <h1 className="text-2xl">Stream</h1>
            <p className="mt-3 text-muted">Clip links and the screen 3 and 4 controls are not in this pass.</p>
          </section>
        ) : (
          <section>
            <h1 className="text-2xl">Posts</h1>
            <p className="mt-3 text-muted">
              Nothing posts from here yet. A post will need a button press and a preview first.
            </p>
          </section>
        )}
      </main>
      <SiteLinks />
    </div>
  );
}

function TabButton({
  current,
  id,
  onSelect,
  children,
}: {
  current: Tab;
  id: Tab;
  onSelect: (id: Tab) => void;
  children: string;
}) {
  const on = current === id;
  return (
    <button
      type="button"
      className={`btn ${on ? "border-accent text-accent" : ""}`}
      aria-current={on ? "page" : undefined}
      onClick={() => onSelect(id)}
    >
      {children}
    </button>
  );
}
