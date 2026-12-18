"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { api, setSessionToken } from "@/lib/api";

type Me = Awaited<ReturnType<typeof api.me>>;

export default function LoginView() {
  const [me, setMe] = useState<Me | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [mode, setMode] = useState<"login" | "onboard">("login");

  const [phone, setPhone] = useState("9898989898");
  const [otp, setOtp] = useState("");

  const [familyName, setFamilyName] = useState("");
  const [parentName, setParentName] = useState("");
  const [parentPhone, setParentPhone] = useState("");
  const [childName, setChildName] = useState("");
  const [childPhone, setChildPhone] = useState("");
  const [monthly, setMonthly] = useState(5000);
  const [perTxn, setPerTxn] = useState(2000);

  const refresh = useCallback(async () => {
    try {
      const identity = await api.me();
      setMe(identity);
      setError(null);
    } catch {
      setMe(null);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const signIn = async () => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const result = await api.login(phone, otp);
      setSessionToken(result.token);
      setNotice(`Signed in as ${result.user.name} (${result.family.name}).`);
      await refresh();
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "Login failed.");
    } finally {
      setBusy(false);
    }
  };

  const signOut = async () => {
    setBusy(true);
    try {
      await api.logout();
    } catch {
      // token may already be expired; clear locally anyway
    }
    setSessionToken(null);
    setMe(null);
    setNotice("Signed out. Demo token is active again.");
    setBusy(false);
  };

  const onboard = async () => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const result = await api.onboard({
        family_name: familyName,
        parent_name: parentName,
        parent_phone: parentPhone,
        child_name: childName,
        child_phone: childPhone,
        monthly_rupees: monthly,
        per_txn_rupees: perTxn,
      });
      setSessionToken(result.token);
      setNotice(
        `Family created: ${result.family_name}. Parent ${result.parent.name} (${result.parent.masked}) can call now.`,
      );
      await refresh();
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "Onboarding failed.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <main className="page">
      <span className="eyebrow">Account</span>
      <h1 className="display">
        Family <em>sign in.</em>
      </h1>
      <p className="lede">
        The child signs in with their phone and one-time code. The session token stays in this
        browser. The demo token is used only when no session exists.
      </p>

      {error ? <p className="alert-line">{error}</p> : null}
      {notice ? <p className="alert-line">{notice}</p> : null}

      {me ? (
        <section className="card" style={{ marginTop: "1.25rem" }}>
          <span className="card-label">Signed in</span>
          <h2 style={{ margin: "0.35rem 0" }}>{me.user.name}</h2>
          <p className="card-sub">
            {me.family.name} · auth mode: <strong>{me.auth_mode}</strong>
            {me.expires_at ? ` · expires ${me.expires_at}` : ""}
          </p>
          <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap", marginTop: "0.75rem" }}>
            <Link className="btn btn-primary" href="/console">
              Open Family Console
            </Link>
            <button type="button" className="btn" onClick={() => void signOut()} disabled={busy}>
              Sign out
            </button>
          </div>
        </section>
      ) : (
        <section className="card" style={{ marginTop: "1.25rem" }}>
          <div style={{ display: "flex", gap: "0.5rem", marginBottom: "0.75rem" }}>
            <button
              type="button"
              className={`btn btn-sm ${mode === "login" ? "btn-primary" : ""}`}
              onClick={() => setMode("login")}
            >
              Sign in
            </button>
            <button
              type="button"
              className={`btn btn-sm ${mode === "onboard" ? "btn-primary" : ""}`}
              onClick={() => setMode("onboard")}
            >
              New family
            </button>
          </div>

          {mode === "login" ? (
            <>
              <span className="card-label">Child sign in</span>
              <div className="field">
                <label htmlFor="login-phone">Phone</label>
                <input
                  id="login-phone"
                  className="input"
                  inputMode="numeric"
                  value={phone}
                  onChange={(event) => setPhone(event.target.value)}
                />
              </div>
              <div className="field">
                <label htmlFor="login-otp">One-time code</label>
                <input
                  id="login-otp"
                  className="input"
                  inputMode="numeric"
                  value={otp}
                  onChange={(event) => setOtp(event.target.value)}
                />
              </div>
              <p className="card-sub">Demo child: 9898989898 · demo code: 246810.</p>
              <button
                type="button"
                className="btn btn-primary"
                onClick={() => void signIn()}
                disabled={busy}
              >
                {busy ? "Signing in…" : "Sign in"}
              </button>
            </>
          ) : (
            <>
              <span className="card-label">Create a family</span>
              <div className="field">
                <label htmlFor="onboard-family">Family name</label>
                <input
                  id="onboard-family"
                  className="input"
                  value={familyName}
                  onChange={(event) => setFamilyName(event.target.value)}
                />
              </div>
              <div className="field">
                <label htmlFor="onboard-parent">Parent name</label>
                <input
                  id="onboard-parent"
                  className="input"
                  value={parentName}
                  onChange={(event) => setParentName(event.target.value)}
                />
              </div>
              <div className="field">
                <label htmlFor="onboard-parent-phone">Parent phone (10 digits)</label>
                <input
                  id="onboard-parent-phone"
                  className="input"
                  inputMode="numeric"
                  value={parentPhone}
                  onChange={(event) => setParentPhone(event.target.value)}
                />
              </div>
              <div className="field">
                <label htmlFor="onboard-child">Child name</label>
                <input
                  id="onboard-child"
                  className="input"
                  value={childName}
                  onChange={(event) => setChildName(event.target.value)}
                />
              </div>
              <div className="field">
                <label htmlFor="onboard-child-phone">Child phone (10 digits)</label>
                <input
                  id="onboard-child-phone"
                  className="input"
                  inputMode="numeric"
                  value={childPhone}
                  onChange={(event) => setChildPhone(event.target.value)}
                />
              </div>
              <div className="field">
                <label htmlFor="onboard-monthly">Monthly cap (rupees)</label>
                <input
                  id="onboard-monthly"
                  className="input"
                  inputMode="numeric"
                  value={monthly}
                  onChange={(event) => setMonthly(Number(event.target.value) || 0)}
                />
              </div>
              <div className="field">
                <label htmlFor="onboard-per-txn">Per-transaction cap (rupees)</label>
                <input
                  id="onboard-per-txn"
                  className="input"
                  inputMode="numeric"
                  value={perTxn}
                  onChange={(event) => setPerTxn(Number(event.target.value) || 0)}
                />
              </div>
              <button
                type="button"
                className="btn btn-primary"
                onClick={() => void onboard()}
                disabled={busy}
              >
                {busy ? "Creating…" : "Create family"}
              </button>
            </>
          )}
        </section>
      )}
    </main>
  );
}
