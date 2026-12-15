import { useEffect, useState } from "react";

import { getMe, type Me } from "./api";
import { Legal } from "./Legal";
import { Login } from "./Login";
import { Shell } from "./Shell";

function route(): "home" | "privacy" | "terms" {
  const base = import.meta.env.BASE_URL.replace(/\/$/, "");
  const path = window.location.pathname.replace(/\/$/, "") || "/";
  const rest = path === base ? "/" : path.startsWith(`${base}/`) ? path.slice(base.length) : path;
  if (rest === "/privacy") return "privacy";
  if (rest === "/terms") return "terms";
  return "home";
}

export default function App() {
  const page = route();
  if (page !== "home") return <Legal page={page} />;
  return <Home />;
}

function Home() {
  const [me, setMe] = useState<Me | null | undefined>(undefined);
  const [error, setError] = useState("");

  useEffect(() => {
    let gone = false;
    getMe()
      .then((next) => {
        if (!gone) setMe(next);
      })
      .catch(() => {
        if (!gone) {
          setMe(null);
          setError("Could not reach the API.");
        }
      });
    return () => {
      gone = true;
    };
  }, []);

  if (me === undefined) {
    return (
      <div className="relative min-h-full">
        <div className="vignette" />
        <p className="relative z-10 p-8 font-mono text-xs tracking-[0.18em] uppercase text-muted">Loading</p>
      </div>
    );
  }
  if (!me) return <Login banner={error} />;
  return <Shell me={me} onSignedOut={() => setMe(null)} />;
}
