"use client";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { useI18n } from "@/components/I18nProvider";
import { Button, Card, inputClass } from "@/components/ui";
import { call } from "@/lib/client";

function LoginForm() {
  const { locale, t } = useI18n();
  const router = useRouter();
  const next = useSearchParams().get("next");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    setBusy(true); setError("");
    try {
      await call("/auth/login", { method: "POST", json: { username: f.get("username"), password: f.get("password") } });
      const safe = next && next.startsWith("/") && !next.startsWith("//") ? next : `/${locale}`;
      router.push(safe); router.refresh();
    } catch {
      setError(t("Wrong username or password."));
      setBusy(false);
    }
  }
  return (
    <Card className="mx-auto mt-12 max-w-sm p-6">
      <h1 className="text-xl font-semibold">{t("Sign in")}</h1>
      <form className="mt-5 space-y-4" onSubmit={submit}>
        <label className="block"><span className="mb-1.5 block text-sm font-medium">{t("Username")}</span>
          <input name="username" required autoComplete="username" className={inputClass} /></label>
        <label className="block"><span className="mb-1.5 block text-sm font-medium">{t("Password")}</span>
          <input name="password" type="password" required autoComplete="current-password" className={inputClass} /></label>
        {error && <p role="alert" className="rounded-lg bg-red-50 px-3 py-2 text-[13.5px] text-danger">{error}</p>}
        <Button type="submit" variant="primary" className="w-full" disabled={busy}>{t("Sign in")}</Button>
      </form>
      <div className="mt-4 flex justify-between text-[13px]">
        <a className="text-brand-700 hover:underline" href={`/${locale}/accounts/password-reset/`}>{t("Forgot your password?")}</a>
        <a className="text-brand-700 hover:underline" href={`/${locale}/accounts/register/`}>{t("Register")}</a>
      </div>
    </Card>
  );
}

export default function LoginPage() {
  return <Suspense><LoginForm /></Suspense>;
}
