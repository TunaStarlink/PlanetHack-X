export type Me = {
  signed_in: true;
  x_user_id: string;
  username: string;
  display_name: string;
  avatar_url: string;
  reauth_required: boolean;
};

export function api(path: string): string {
  const base = import.meta.env.BASE_URL.replace(/\/$/, "");
  return `${base}/api${path}`;
}

export async function getMe(): Promise<Me | null> {
  const res = await fetch(api("/me"), { credentials: "same-origin" });
  if (res.status === 401) return null;
  if (!res.ok) throw new Error(String(res.status));
  return res.json();
}

export function postAuth(path: string): Promise<Response> {
  return fetch(api(path), { method: "POST", credentials: "same-origin" });
}
