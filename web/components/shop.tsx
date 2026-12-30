"use client";
import Link from "next/link";
import dynamic from "next/dynamic";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import {
  useCallback,
  useEffect,
  useRef,
  useState,
  Suspense,
  FormEvent,
} from "react";
import {
  Upload,
  Box,
  Layers,
  Package,
  User,
  Menu,
  X,
  Check,
  Plus,
  Minus,
  Trash2,
  FileBox,
  Download,
  Clock,
  Mail,
  LogOut,
  ChevronLeft,
  ChevronRight,
  Camera as Instagram,
  MessageCircle,
  AlertCircle,
  CheckCircle2,
  Grip,
  Rotate3D,
  ShieldCheck,
} from "lucide-react";
import FilamentSelect from "./filament-select";
import type {
  Account,
  Draft,
  Material,
  Address,
  Order,
  Capabilities,
  Item,
} from "@/lib/types";
const Playground = dynamic(() => import("./playground"), {
  ssr: false,
  loading: () => (
    <div className="scene-loading">
      <Box size={40} />A little inspiration is loading.
    </div>
  ),
});
const ModelViewer = dynamic(() => import("./model-viewer"), {
  ssr: false,
  loading: () => <div className="viewer-message">Loading preview…</div>,
});
async function api<T = unknown>(
  path: string,
  method = "GET",
  body?: unknown,
  revision?: number,
): Promise<T> {
  const r = await fetch("/api/shop/" + path, {
    method,
    headers: {
      "Content-Type": "application/json",
      ...(revision !== undefined ? { "If-Match": String(revision) } : {}),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
    cache: "no-store",
  });
  const json = await r.json();
  if (!r.ok)
    throw new Error(
      json.error?.message || "Something went wrong. Please try again.",
    );
  return json.data;
}
function Notice({
  children,
  success = false,
}: {
  children: React.ReactNode;
  success?: boolean;
}) {
  return (
    <div className={`notice ${success ? "success" : ""}`} role="status">
      {success ? <CheckCircle2 size={19} /> : <AlertCircle size={19} />}
      <span>{children}</span>
    </div>
  );
}
function Field({
  label,
  name,
  type = "text",
  required = true,
  autoComplete,
  placeholder,
}: {
  label: string;
  name: string;
  type?: string;
  required?: boolean;
  autoComplete?: string;
  placeholder?: string;
}) {
  return (
    <label className="field">
      <span>
        {label}
        {!required && <small>Optional</small>}
      </span>
      <input
        name={name}
        type={type}
        required={required}
        autoComplete={autoComplete}
        placeholder={placeholder}
        maxLength={type === "password" ? 128 : 200}
        minLength={type === "password" ? 12 : undefined}
      />
    </label>
  );
}
function Brand() {
  return (
    <Link href="/" className="brand" aria-label="Print Studio home">
      <span className="brand-icon">
        <Box size={22} strokeWidth={2.4} />
      </span>
      PRINT STUDIO<span className="brand-period">.</span>
    </Link>
  );
}
function GoogleIcon() {
  return (
    <svg width="19" height="19" viewBox="0 0 24 24" aria-hidden="true">
      <path
        fill="#4285F4"
        d="M21.6 12.2c0-.7-.1-1.4-.2-2.1H12v4h5.4a4.6 4.6 0 0 1-2 3v2.5h3.2c1.9-1.8 3-4.3 3-7.4Z"
      />
      <path
        fill="#34A853"
        d="M12 22c2.7 0 5-1 6.6-2.4L15.4 17c-.9.6-2.1 1-3.4 1-2.6 0-4.8-1.8-5.6-4.1H3.1v2.6A10 10 0 0 0 12 22Z"
      />
      <path
        fill="#FBBC05"
        d="M6.4 13.9a6 6 0 0 1 0-3.8V7.5H3.1a10 10 0 0 0 0 9l3.3-2.6Z"
      />
      <path
        fill="#EA4335"
        d="M12 6c1.5 0 2.8.5 3.8 1.5l2.8-2.8A9.6 9.6 0 0 0 12 2a10 10 0 0 0-8.9 5.5l3.3 2.6C7.2 7.8 9.4 6 12 6Z"
      />
    </svg>
  );
}
function Auth({
  onLogin,
  cap,
}: {
  onLogin: () => void;
  cap: Capabilities | null;
}) {
  const pathname = usePathname(),
    params = useSearchParams();
  const register = pathname === "/register",
    verify = pathname === "/verify",
    reset = pathname === "/reset-password",
    forgot = pathname === "/forgot-password";
  const [busy, setBusy] = useState(false),
    [error, setError] = useState(""),
    [message, setMessage] = useState("");
  useEffect(() => {
    setMessage("");
    setError(
      params.get("error") === "original"
        ? "Use the sign-in method you originally registered with."
        : params.get("error")
          ? "Google sign-in could not be completed. Please try again."
          : "",
    );
  }, [pathname, params]);
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setBusy(true);
    setError("");
    const data = Object.fromEntries(new FormData(e.currentTarget));
    try {
      if (verify) {
        const r = await api<{ message: string }>("auth/verify", "POST", {
          token: params.get("token"),
        });
        setMessage(r.message);
      } else if (reset) {
        const r = await api<{ message: string }>("auth/reset", "POST", {
          token: params.get("token"),
          password: data.password,
        });
        setMessage(r.message);
      } else if (forgot) {
        const r = await api<{ message: string }>(
          "auth/reset-request",
          "POST",
          data,
        );
        setMessage(r.message);
      } else if (register) {
        const r = await api<{ message: string }>("auth/register", "POST", data);
        setMessage(r.message);
      } else {
        await api("auth/login", "POST", data);
        onLogin();
      }
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <main className="auth-layout">
      <section className="auth-story">
        <Brand />
        <div>
          <h1>
            Your next idea.
            <br />
            Made real.
          </h1>
          <p>
            From your first prototype to something
            <br className="desktop-only" /> with your name on it.
          </p>
          <div className="auth-sculpture" aria-hidden="true">
            <div className="sculpture-blue">
              p<span>•</span>
            </div>
            <div className="sculpture-apricot">s</div>
          </div>
        </div>
        <p className="auth-foot">
          A little imagination. A whole new dimension.
        </p>
      </section>
      <section className="auth-panel">
        <div className="mobile-brand">
          <Brand />
        </div>
        <div className="auth-form">
          <h2>
            {verify
              ? "Make it official."
              : reset
                ? "A fresh start."
                : forgot
                  ? "Forgot your password?"
                  : register
                    ? "Make room for your ideas."
                    : "Good to see you."}
          </h2>
          <p className="muted">
            {verify
              ? "Verify your email to start creating."
              : reset
                ? "Choose a new password for your account."
                : forgot
                  ? "We’ll email you a link to reset it."
                  : register
                    ? "Create your account and start your next print."
                    : "Sign in to start a print or pick up where you left off."}
          </p>
          {error && <Notice>{error}</Notice>}
          {message && <Notice success>{message}</Notice>}
          {message ? (
            <Link className="button primary full" href="/login">
              Back to sign in
            </Link>
          ) : (
            <form onSubmit={submit}>
              {register && (
                <Field label="Your name" name="name" autoComplete="name" />
              )}
              {!verify && !reset && (
                <Field
                  label="Email address"
                  name="email"
                  type="email"
                  autoComplete="email"
                  placeholder="you@example.com"
                />
              )}
              {!verify && !forgot && (
                <Field
                  label={reset ? "New password" : "Password"}
                  name="password"
                  type="password"
                  autoComplete={
                    register || reset ? "new-password" : "current-password"
                  }
                />
              )}{" "}
              {register && (
                <p className="field-note">
                  Use at least 12 characters. We’ll send you a verification
                  link.
                </p>
              )}
              {!register && !forgot && !verify && !reset && (
                <Link className="forgot-link" href="/forgot-password">
                  Forgot password?
                </Link>
              )}
              <button className="button primary full" disabled={busy}>
                {busy ? (
                  <>
                    <span className="spinner" />
                    Just a moment…
                  </>
                ) : verify ? (
                  "Verify my email"
                ) : reset ? (
                  "Update password"
                ) : forgot ? (
                  "Send reset link"
                ) : register ? (
                  "Create account"
                ) : (
                  "Sign in"
                )}
              </button>
            </form>
          )}
          {!verify && !reset && !forgot && !message && (
            <>
              <div className="or">
                <span>or</span>
              </div>
              <a
                href="/api/google/start"
                className="button google full"
              >
                <GoogleIcon />
                Continue with Google
              </a>
              <p className="auth-switch">
                {register ? "Already have an account?" : "New around here?"}{" "}
                <Link href={register ? "/login" : "/register"}>
                  {register ? "Sign in" : "Create an account"}
                </Link>
              </p>
            </>
          )}
          {forgot && (
            <Link href="/login" className="text-link">
              <ChevronLeft size={16} />
              Back to sign in
            </Link>
          )}
          <div className="secure-note">
            <ShieldCheck size={16} />
            Your files stay private. Your ideas stay yours.
          </div>
        </div>
      </section>
    </main>
  );
}
function Support({ cap }: { cap: Capabilities | null }) {
  return (
    <div className="support-links">
      {cap?.support.instagram && (
        <a href={cap.support.instagram} target="_blank" rel="noreferrer">
          <Instagram size={19} />
          Instagram
        </a>
      )}
      {cap?.support.whatsapp && (
        <a href={cap.support.whatsapp} target="_blank" rel="noreferrer">
          <MessageCircle size={19} />
          WhatsApp
        </a>
      )}
      {!cap?.support.instagram && !cap?.support.whatsapp && (
        <span>Contact details will be available here soon.</span>
      )}
    </div>
  );
}
function Home({
  cap,
  drafts,
}: {
  cap: Capabilities | null;
  drafts: { id: string; count: number; created: number }[];
}) {
  return (
    <>
      <section className="hero hero-with-playground">
        <div className="hero-copy">
          <h1>
            Your ideas, in
            <br />
            three dimensions<span>.</span>
          </h1>
          <p>
            Upload your model. Choose your materials.
            <br className="desktop-only" /> Preview your print. We’ll make it
            real.
          </p>
          <Link href="/print" className="button primary hero-button">
            <Upload size={21} />
            Upload your model
          </Link>
          <div className="file-hint">
            STL or 3MF
            <span />
            100 MB per file
            <span />
            Up to 4 colors
          </div>
        </div>
        <Playground />
      </section>
      <ol className="how-it-works">
        {[
          ["Upload", "Bring your STL or 3MF file."],
          ["Make it yours", "Choose materials and colors."],
          ["Review & approve", "See it before we print it."],
          ["We take it from here", "Follow your print in My orders."],
        ].map(([title, desc], i) => (
          <li key={title}>
            <span className="step-number">
              {String(i + 1).padStart(2, "0")}
            </span>
            <div>
              <h3>{title}</h3>
              <p>{desc}</p>
            </div>
          </li>
        ))}
      </ol>
      {drafts.length > 0 && (
        <section className="resume">
          <div>
            <h2>A work in progress?</h2>
            <p className="muted">Your ideas are right where you left them.</p>
          </div>
          {drafts.slice(0, 2).map((d) => (
            <Link
              href={"/print?draft=" + d.id}
              key={d.id}
              className="resume-link"
            >
              <FileBox size={25} />
              <span>
                {d.count} model{d.count !== 1 ? "s" : ""}
                <small>
                  Saved {new Date(d.created * 1000).toLocaleDateString("en-GB")}
                </small>
              </span>
              <ChevronRight size={20} />
            </Link>
          ))}
        </section>
      )}
      <footer className="home-footer">
        <div>
          <strong>No file? No problem.</strong>
          <span> Let’s talk about your idea.</span>
        </div>
        <Support cap={cap} />
      </footer>
    </>
  );
}
function Steps({
  step,
  setStep,
}: {
  step: number;
  setStep: (s: number) => void;
}) {
  return (
    <ol className="workflow-steps">
      {["Upload", "Options", "Review", "Checkout"].map((label, i) => (
        <li
          key={label}
          className={`${step === i ? "current" : ""} ${step > i ? "complete" : ""}`}
        >
          <button
            onClick={() => setStep(i)}
            aria-current={step === i ? "step" : undefined}
          >
            <span>{step > i ? <Check size={17} /> : i + 1}</span>
            {label}
          </button>
        </li>
      ))}
    </ol>
  );
}
function PrintFlow({ cap }: { cap: Capabilities | null }) {
  const [previewReady, setPreviewReady] = useState(false);
  const onPreviewReady = useCallback(
    (ready: boolean) => setPreviewReady(ready),
    [],
  );
  const params = useSearchParams(),
    router = useRouter();
  const [draft, setDraft] = useState<Draft | null>(null),
    [active, setActive] = useState(""),
    [step, setStep] = useState(0),
    [materials, setMaterials] = useState<Material[]>([]),
    [presets, setPresets] = useState<{ id: string; name: string }[]>([]),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false),
    [uploading, setUploading] = useState(""),
    [dragOver, setDragOver] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const draftRef = useRef<Draft | null>(null);
  const mutationInFlight = useRef(false);
  draftRef.current = draft;
  const adopt = useCallback((d: Draft) => {
    setDraft((previous) =>
      previous?.id === d.id && previous.revision > d.revision ? previous : d,
    );
    setActive((old) =>
      d.items.some((i) => i.id === old) ? old : d.items[0]?.id || "",
    );
  }, []);
  useEffect(() => {
    let alive = true;
    const ident = params.get("draft");
    setError("");
    Promise.all([
      ident ? api<Draft>("drafts/" + ident) : api<Draft>("drafts", "POST"),
      api<{ materials: Material[]; presets: { id: string; name: string }[] }>(
        "materials",
      ),
    ])
      .then(([d, m]) => {
        if (!alive) return;
        adopt(d);
        setMaterials(m.materials);
        setPresets(m.presets);
        if (!ident) router.replace("/print?draft=" + d.id);
      })
      .catch((e) => alive && setError(e.message));
    return () => {
      alive = false;
    };
  }, [params, adopt, router]);
  useEffect(() => {
    if (
      !draft?.items.some(
        (i) =>
          ["queued", "processing"].includes(i.state) ||
          ["pending", "processing"].includes(i.estimate?.state || ""),
      )
    )
      return;
    const timer = setInterval(() => {
      const current = draftRef.current;
      if (current && !uploading && !busy)
        api<Draft>("drafts/" + current.id)
          .then(adopt)
          .catch(() => {});
    }, 3000);
    return () => clearInterval(timer);
  }, [draft, adopt, uploading, busy]);
  async function files(list: FileList | null) {
    if (!list || !draftRef.current) return;
    setError("");
    setBusy(true);
    let current = draftRef.current;
    try {
      if (current.items.length + list.length > 10)
        throw Error("You can upload up to 10 models per order.");
      for (const file of Array.from(list)) {
        if (!/\.(stl|3mf)$/i.test(file.name))
          throw Error("Choose STL or 3MF files.");
        if (file.size > 100_000_000 || file.size === 0)
          throw Error(
            "Each file must contain a model and be no larger than 100 MB.",
          );
        setUploading(file.name);
        current = await api<Draft>(
          `drafts/${current.id}/items`,
          "POST",
          { name: file.name, bytes: file.size },
          current.revision,
        );
        adopt(current);
        const item = current.items.find(
          (i) => i.state === "uploading" && i.name === file.name,
        )!;
        const r = await fetch(`/api/files/${current.id}/${item.id}`, {
          method: "PUT",
          body: file,
        });
        const data = await r.json();
        if (!r.ok)
          throw Error(
            data.error?.message || "Upload failed. Please try again.",
          );
        current = data.data;
        adopt(current);
      }
    } catch (e) {
      setError((e as Error).message);
      if (current)
        api<Draft>("drafts/" + current.id)
          .then(adopt)
          .catch(() => {});
    } finally {
      setBusy(false);
      setUploading("");
      if (input.current) input.current.value = "";
    }
  }
  async function update(
    item: Item,
    body: unknown,
    method = "PATCH",
    suffix = "",
  ) {
    const current = draftRef.current;
    if (!current || mutationInFlight.current) return false;
    mutationInFlight.current = true;
    setBusy(true);
    setError("");
    try {
      adopt(
        await api<Draft>(
          `drafts/${current.id}/items/${item.id}${suffix}`,
          method,
          body,
          current.revision,
        ),
      );
      return true;
    } catch (e) {
      setError((e as Error).message);
      await api<Draft>("drafts/" + current.id)
        .then(adopt)
        .catch(() => {});
      return false;
    } finally {
      mutationInFlight.current = false;
      setBusy(false);
    }
  }
  const item = draft?.items.find((i) => i.id === active),
    allReady =
      !!draft?.items.length && draft.items.every((i) => i.state === "ready"),
    allApproved = allReady && draft!.items.every((i) => !!i.approval);
  const colors =
    item?.options.filaments
      ?.map((id) => materials.find((m) => m.id === id))
      .filter((v): v is Material => !!v) || [];
  const sourceRegions = item?.analysis.sourceRegions?.length
    ? item.analysis.sourceRegions
    : (item?.analysis.sourceColors || []).map((color, i) => ({
        id: color,
        color,
        label: `Original color ${i + 1}`,
      }));
  const sourceColors = sourceRegions.map((r) => r.id);
  const colorMappingComplete =
    sourceColors.length <= 1 ||
    sourceColors.every((source) =>
      materials.some(
        (material) => material.id === item?.options.colorMap?.[source],
      ),
    );
  async function approve() {
    if (!item) return;
    const sorted = (value: unknown): unknown =>
      Array.isArray(value)
        ? value.map(sorted)
        : value && typeof value === "object"
          ? Object.fromEntries(
              Object.entries(value as Record<string, unknown>)
                .sort(([a], [b]) => a.localeCompare(b))
                .map(([k, v]) => [k, sorted(v)]),
            )
          : value;
    const config = JSON.stringify(
      sorted({
        sha: item.sha256,
        options: item.options,
        unit: item.format === "stl" ? "cm" : "declared",
      }),
    );
    const hash = Array.from(
      new Uint8Array(
        await crypto.subtle.digest("SHA-256", new TextEncoder().encode(config)),
      ),
    )
      .map((v) => v.toString(16).padStart(2, "0"))
      .join("");
    await update(item, { configHash: hash }, "POST", "/approval");
  }
  return (
    <div className="workflow">
      <Steps
        step={step}
        setStep={(s) => {
          if (s === 0 || draft?.items.length) setStep(s);
        }}
      />
      {error && <Notice>{error}</Notice>}
      {!draft && !error && (
        <div className="loading-panel">
          <span className="spinner" />
          Opening your workspace…
        </div>
      )}
      {step === 0 ? (
        <>
          <div className="section-heading">
            <div>
              <h1>Let’s make something.</h1>
              <p>Upload your models. We’ll take it from there.</p>
            </div>
            <span className="quiet-count">
              {draft?.items.length || 0} / 10 models
            </span>
          </div>
          <div
            className={`drop-zone ${dragOver ? "drag-over" : ""}`}
            onDragOver={(e) => {
              e.preventDefault();
              setDragOver(true);
            }}
            onDragLeave={() => setDragOver(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDragOver(false);
              if (!busy) files(e.dataTransfer.files);
            }}
          >
            <div className="upload-symbol">
              <Upload size={34} strokeWidth={1.6} />
            </div>
            <h2>
              {uploading
                ? "Uploading your idea…"
                : "Your next print starts here."}
            </h2>
            <p>{uploading || "Drag your files here, or choose them below."}</p>
            <button
              className="button primary"
              onClick={() => input.current?.click()}
              disabled={!draft || busy || draft.items.length >= 10}
            >
              {busy ? <span className="spinner" /> : <Plus size={19} />}Choose
              files
            </button>
            <input
              ref={input}
              type="file"
              multiple
              accept=".stl,.3mf"
              onChange={(e) => files(e.target.files)}
              hidden
            />
            <span className="muted small">
              STL or 3MF · Up to 100 MB each · Up to 10 models
            </span>
          </div>
          <p className="unit-note">
            <ShieldCheck size={17} />
            STL files use millimetres. We keep your model’s original proportions
            and don’t repair or resize it.
          </p>
          <div className="uploaded-list">
            {draft?.items.map((i) => (
              <div className="uploaded-row" key={i.id}>
                <span className="file-icon">
                  <FileBox size={24} />
                </span>
                <div className="file-meta">
                  <strong>{i.name}</strong>
                  <span>
                    {(i.bytes / 1e6).toFixed(1)} MB{" "}
                    <span className="separator">·</span>{" "}
                    {i.state === "ready"
                      ? "Ready for options"
                      : i.state === "rejected" || i.state === "failed"
                        ? i.error || "Please contact us about this file."
                        : i.state === "uploading"
                          ? "Upload not completed"
                          : "Checking your model…"}
                  </span>
                </div>
                {i.state === "ready" ? (
                  <CheckCircle2 className="green" size={21} />
                ) : ["queued", "processing"].includes(i.state) ? (
                  <span className="spinner" />
                ) : (
                  <AlertCircle size={20} />
                )}
                <button
                  className="icon-button"
                  aria-label={"Remove " + i.name}
                  disabled={busy}
                  onClick={() => update(i, undefined, "DELETE")}
                >
                  <X size={19} />
                </button>
              </div>
            ))}
          </div>
          <div className="workflow-bottom">
            <Link href="/help" className="text-link">
              No model file? Let’s talk.
            </Link>
            <button
              className="button primary"
              disabled={!allReady || busy}
              onClick={() => setStep(1)}
            >
              Choose print options
              <ChevronRight size={18} />
            </button>
          </div>
        </>
      ) : step === 1 || step === 2 ? (
        <>
          <div className="section-heading">
            <div>
              <h1>
                {step === 1
                  ? "The details make it yours."
                  : "A final look. Your way."}
              </h1>
              <p>
                {step === 1
                  ? "Choose your filament, colors and quantity for each model."
                  : "Review each model and approve its filament colors."}
              </p>
            </div>
          </div>
          {materials.some((m) => m.testOnly) && (
            <p className="unit-note">
              Test colours · Official Bambu Lab PLA Basic shades for previews.
              Not live stock; checkout is disabled.
            </p>
          )}
          <div className="model-tabs" role="tablist" aria-label="Your models">
            {draft?.items.map((i) => (
              <button
                role="tab"
                aria-selected={active === i.id}
                className={active === i.id ? "selected" : ""}
                onClick={() => setActive(i.id)}
                key={i.id}
              >
                <FileBox size={20} />
                <span>{i.name}</span>
                {i.approval && <CheckCircle2 size={18} className="green" />}
              </button>
            ))}
          </div>
          {item && (
            <div className="options-layout">
              <div className="preview-panel">
                {item.state === "ready" ? (
                  <ModelViewer
                    key={item.id}
                    url={`/api/files/${draft!.id}/${item.id}${item.analysis.previewFormat ? "?preview=3" : ""}`}
                    format={item.format}
                    color={sourceColors.length > 1 ? undefined : colors[0]?.hex}
                    mapping={Object.fromEntries(
                      Object.entries(item.options.colorMap || {}).map(
                        ([source, id]) => [
                          source,
                          materials.find((m) => m.id === id)?.hex ||
                            sourceRegions.find((r) => r.id === source)?.color ||
                            source,
                        ],
                      ),
                    )}
                    onReady={onPreviewReady}
                  />
                ) : (
                  <div className="viewer-message">
                    {item.error || "Your model is being checked."}
                  </div>
                )}
                <div className="preview-caption">
                  <Rotate3D size={16} />
                  Your model, in three dimensions.
                  <a
                    href={`/api/files/${draft!.id}/${item.id}?download`}
                    aria-label="Download original model"
                  >
                    <Download size={17} />
                  </a>
                </div>
              </div>
              <div className="options-panel">
                <div className="model-title">
                  <FileBox size={20} />
                  <h2>{item.name}</h2>
                </div>
                {step === 1 ? (
                  <>
                    <div className="option-row">
                      <label>Copies</label>
                      <div className="quantity">
                        <button
                          aria-label="One fewer copy"
                          disabled={busy || item.quantity <= 1}
                          onClick={() =>
                            update(item, { quantity: item.quantity - 1 })
                          }
                        >
                          <Minus size={17} />
                        </button>
                        <strong>{item.quantity}</strong>
                        <button
                          aria-label="One more copy"
                          disabled={busy || item.quantity >= 5}
                          onClick={() =>
                            update(item, { quantity: item.quantity + 1 })
                          }
                        >
                          <Plus size={17} />
                        </button>
                      </div>
                    </div>
                    <p className="field-note">
                      Need more than 5? <Link href="/help">Get in touch.</Link>
                    </p>
                    <div className="option-section">
                      <label htmlFor="preset">Print preset</label>
                      <select
                        id="preset"
                        value={item.options.preset || ""}
                        disabled={!presets.length || busy}
                        onChange={(e) =>
                          update(item, {
                            options: {
                              ...item.options,
                              preset: e.target.value,
                            },
                          })
                        }
                      >
                        <option value="">
                          {presets.length
                            ? "Choose a preset"
                            : "Presets will be available soon"}
                        </option>
                        {presets.map((p) => (
                          <option value={p.id} key={p.id}>
                            {p.name}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="option-section">
                      <label>
                        Filament colors{" "}
                        <span className="muted small">Up to 4 per model</span>
                      </label>
                      {materials.length && sourceColors.length > 1 ? (
                        <div className="color-mapping">
                          {sourceColors.map((source, index) => (
                            <FilamentSelect
                              key={`${item.id}-${source}`}
                              label={sourceRegions[index].label}
                              sourceColor={sourceRegions[index].color}
                              materials={materials}
                              value={item.options.colorMap?.[source] || ""}
                              disabled={busy}
                              onChange={async (value) => {
                                const map = {
                                  ...item.options.colorMap,
                                  [source]: value,
                                };
                                return update(item, {
                                  options: {
                                    ...item.options,
                                    colorMap: map,
                                    filaments: [...new Set(Object.values(map))],
                                  },
                                });
                              }}
                            />
                          ))}
                        </div>
                      ) : materials.length ? (
                        <div className="material-list">
                          {materials.map((m) => (
                            <button
                              key={m.id}
                              className={`material-option ${item.options.filaments?.includes(m.id) ? "chosen" : ""}`}
                              disabled={
                                busy ||
                                (!item.options.filaments?.includes(m.id) &&
                                  (item.options.filaments?.length || 0) >= 4)
                              }
                              onClick={() => {
                                const previous = item.options.filaments || [];
                                update(item, {
                                  options: {
                                    ...item.options,
                                    filaments: previous.includes(m.id)
                                      ? []
                                      : [m.id],
                                  },
                                });
                              }}
                            >
                              <span
                                className="swatch"
                                style={{ background: m.hex }}
                              />
                              {m.color}
                              <small>{m.material}</small>
                              {item.options.filaments?.includes(m.id) && (
                                <Check size={17} />
                              )}
                            </button>
                          ))}
                        </div>
                      ) : (
                        <div className="inline-empty">
                          <Layers size={23} />
                          <p>
                            Available filaments will appear here.
                            <br />
                            Your model is safely saved for later.
                          </p>
                        </div>
                      )}
                    </div>
                  </>
                ) : (
                  <>
                    <p className="muted">
                      Make sure the proposed colors are right for this model
                      before continuing.
                    </p>
                    <div className="review-colors">
                      {colors.map((c) => (
                        <span key={c.id}>
                          <i className="swatch" style={{ background: c.hex }} />
                          {c.color}
                          <small>{c.material}</small>
                        </span>
                      ))}
                    </div>
                    {!colors.length && (
                      <Notice>
                        Choose available filament colors in Options before
                        approving this model.
                      </Notice>
                    )}
                    {!colorMappingComplete && (
                      <Notice>
                        Choose an available filament for every original color in
                        Options before approving this model.
                      </Notice>
                    )}
                    <button
                      className={`approval-button ${item.approval ? "approved" : ""}`}
                      disabled={
                        busy ||
                        !colors.length ||
                        !colorMappingComplete ||
                        !previewReady ||
                        item.state !== "ready"
                      }
                      onClick={approve}
                    >
                      {item.approval ? (
                        <CheckCircle2 size={21} />
                      ) : (
                        <span className="empty-check" />
                      )}
                      {item.approval
                        ? "Colors approved"
                        : "I approve these colors"}
                    </button>
                    <p className="field-note">
                      Screen colors are a guide. Physical filament shades can
                      vary.
                    </p>
                    <div className="price-pending">
                      <span>Estimated filament use</span>
                      <strong aria-live="polite">
                        {item.estimate?.state === "ready" &&
                        item.estimate.totalMilligrams
                          ? `${(item.estimate.totalMilligrams / 1000).toLocaleString("en", { maximumFractionDigits: 1 })} g for ${item.quantity} ${item.quantity === 1 ? "copy" : "copies"}`
                          : item.estimate?.state === "unavailable"
                            ? "Contact us for a print estimate"
                            : item.estimate?.state === "choose_options"
                              ? "Choose colours to estimate"
                              : "Calculating filament use…"}
                      </strong>
                      <small>
                        Bambu A1 ·{" "}
                        {item.estimate?.preset ||
                          presets.find((p) => p.id === item.options.preset)
                            ?.name ||
                          "Standard"}
                        . Includes supports and color-change waste.
                      </small>
                    </div>
                  </>
                )}
              </div>
            </div>
          )}
          <div className="workflow-bottom">
            <button className="text-link" onClick={() => setStep(step - 1)}>
              <ChevronLeft size={17} />
              Back
            </button>
            <div className="next-with-note">
              {step === 2 && (
                <span className="muted small">
                  {draft?.items.filter((i) => i.approval).length || 0} of{" "}
                  {draft?.items.length || 0} models approved
                </span>
              )}
              <button
                className="button primary"
                disabled={busy || (step === 2 && !allApproved)}
                onClick={() => setStep(step + 1)}
              >
                {step === 1 ? "Review models" : "Continue to checkout"}
                <ChevronRight size={18} />
              </button>
            </div>
          </div>
        </>
      ) : (
        <Checkout draft={draft} cap={cap} back={() => setStep(2)} />
      )}
    </div>
  );
}
function Checkout({
  draft,
  cap,
  back,
}: {
  draft: Draft | null;
  cap: Capabilities | null;
  back: () => void;
}) {
  const router = useRouter();
  type Quote = {
    id: string;
    expiresAt: number;
    totalPiastres: number;
    deliveryPiastres: number;
    discountPiastres: number;
    items: {
      id: string;
      amountPiastres: number;
      filamentUsage: { milligrams: number }[];
    }[];
  };
  const [quote, setQuote] = useState<Quote | null>(null),
    [refreshQuote, setRefreshQuote] = useState(0),
    [promo, setPromo] = useState(""),
    [appliedPromo, setAppliedPromo] = useState("");
  const orderKey = useRef("");
  const money = (amount: number) =>
    new Intl.NumberFormat("en-EG", {
      style: "currency",
      currency: "EGP",
      currencyDisplay: "code",
    }).format(amount / 100);
  const [addresses, setAddresses] = useState<Address[]>([]),
    [selected, setSelected] = useState(""),
    [newAddress, setNewAddress] = useState(false),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  useEffect(() => {
    api<Address[]>("addresses")
      .then(setAddresses)
      .catch(() => {});
  }, []);
  useEffect(() => {
    setQuote(null);
    if (
      !selected ||
      !cap?.pricing ||
      !draft?.items.length ||
      draft.items.some((i) => !i.approval)
    )
      return;
    let alive = true;
    api<Quote>("quotes", "POST", {
      draftId: draft.id,
      addressId: selected,
      promoCode: appliedPromo,
    })
      .then((q) => {
        if (alive) setQuote(q);
      })
      .catch((e) => {
        if (alive) setError(e.message);
      });
    return () => {
      alive = false;
    };
  }, [
    selected,
    cap?.pricing,
    draft?.id,
    draft?.revision,
    refreshQuote,
    appliedPromo,
  ]);
  useEffect(() => {
    if (!quote) return;
    const timer = setTimeout(
      () => {
        setQuote(null);
        setError("Your quote expired. Refresh the price before confirming.");
      },
      Math.max(0, quote.expiresAt * 1000 - Date.now()),
    );
    return () => clearTimeout(timer);
  }, [quote]);
  async function confirm() {
    if (!quote || !selected) return;
    setBusy(true);
    setError("");
    if (!orderKey.current) orderKey.current = crypto.randomUUID();
    try {
      await api("orders", "POST", {
        quoteId: quote.id,
        addressId: selected,
        idempotencyKey: orderKey.current,
      });
      router.push("/orders");
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  async function save(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setBusy(true);
    try {
      const address = await api<Address>(
        "addresses",
        "POST",
        Object.fromEntries(new FormData(e.currentTarget)),
      );
      setAddresses((a) => [...a, address]);
      setSelected(address.id);
      setNewAddress(false);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <div className="section-heading">
        <div>
          <h1>One step closer.</h1>
          <p>Your models. Your delivery details. All in one place.</p>
        </div>
      </div>
      {error && <Notice>{error}</Notice>}
      <div className="checkout-layout">
        <section>
          <h2>Where should we send it?</h2>
          <p className="muted">Choose an address for this order.</p>
          {addresses.map((a) => (
            <label
              key={a.id}
              className={`address-choice ${selected === a.id ? "selected" : ""}`}
            >
              <input
                type="radio"
                name="address"
                checked={selected === a.id}
                onChange={() => setSelected(a.id)}
              />
              <div>
                <strong>{a.data.fullName}</strong>
                <p>
                  {a.data.building} {a.data.street}, {a.data.city},{" "}
                  {a.data.governorate}
                </p>
                <span>{a.data.phone}</span>
              </div>
            </label>
          ))}
          {!newAddress && (
            <button
              className="button secondary"
              onClick={() => setNewAddress(true)}
            >
              <Plus size={18} />
              Add delivery address
            </button>
          )}
          {newAddress && (
            <form onSubmit={save} className="address-form">
              <Field name="fullName" label="Full name" autoComplete="name" />
              <Field
                name="phone"
                label="Contact phone number"
                autoComplete="tel"
                type="tel"
              />
              <div className="form-grid">
                <Field name="governorate" label="Governorate" />
                <Field name="city" label="City / area" />
              </div>
              <Field name="street" label="Street" />
              <div className="form-grid">
                <Field name="building" label="Building" />
                <Field name="apartment" label="Apartment" required={false} />
                <Field name="floor" label="Floor" required={false} />
                <Field
                  name="landmark"
                  label="Nearby landmark"
                  required={false}
                />
              </div>
              <div className="button-row">
                <button className="button primary" disabled={busy}>
                  Save address
                </button>
                <button
                  type="button"
                  className="text-link"
                  onClick={() => setNewAddress(false)}
                >
                  Cancel
                </button>
              </div>
            </form>
          )}
        </section>
        <aside className="order-summary">
          <h2>Your print, at a glance.</h2>
          {draft?.items.map((i) => (
            <div className="summary-item" key={i.id}>
              <FileBox size={20} />
              <span>
                {i.name}
                <small>
                  {i.quantity} cop{i.quantity === 1 ? "y" : "ies"}
                </small>
              </span>
              <CheckCircle2 size={17} className="green" />
            </div>
          ))}
          <div className="summary-total">
            <span>Total</span>
            <strong>
              {quote ? money(quote.totalPiastres) : "Awaiting quote"}
            </strong>
          </div>
          <p className="muted small">
            Your price and delivery cost will be confirmed before you place an
            order.
          </p>
          {quote && (
            <>
              <div className="summary-total">
                <span>Delivery</span>
                <span>{money(quote.deliveryPiastres)}</span>
              </div>
              {quote.discountPiastres > 0 && (
                <div className="summary-total">
                  <span>Discount</span>
                  <span>−{money(quote.discountPiastres)}</span>
                </div>
              )}
              <div className="summary-total">
                <span>Estimated filament use</span>
                <strong>
                  {(
                    quote.items
                      .flatMap((i) => i.filamentUsage)
                      .reduce((sum, u) => sum + u.milligrams, 0) / 1000
                  ).toLocaleString("en-GB", { maximumFractionDigits: 1 })}{" "}
                  g
                </strong>
              </div>
              <p className="field-note">
                Includes all filament, supports and color-change waste.
              </p>
            </>
          )}
          {cap?.pricing ? (
            <>
              <label className="field">
                <span>
                  Promo code <small>Optional</small>
                </span>
                <input
                  value={promo}
                  onChange={(e) => setPromo(e.target.value)}
                  maxLength={80}
                />
              </label>
              <div className="button-row">
                <button
                  className="text-link"
                  disabled={!selected || busy}
                  onClick={() => {
                    setAppliedPromo(promo);
                    setRefreshQuote((v) => v + 1);
                  }}
                >
                  Apply code / refresh price
                </button>
              </div>
              {quote && cap.cod && (
                <p className="field-note">
                  Payment: cash on delivery. Confirming reserves the filament
                  for your print.
                </p>
              )}
            </>
          ) : (
            <Notice>
              Online checkout isn’t available yet. Your draft is saved. Contact
              us to arrange your print.
            </Notice>
          )}
          <Support cap={cap} />
        </aside>
      </div>
      <div className="workflow-bottom">
        <button className="text-link" onClick={back}>
          <ChevronLeft size={17} />
          Back to review
        </button>
        <button
          className="button primary"
          disabled={busy || !quote || !cap?.cod || !selected}
          onClick={confirm}
          title={
            !quote ? "Confirm your price and delivery details first" : undefined
          }
        >
          {busy ? "Confirming…" : "Confirm order"}
        </button>
      </div>
    </>
  );
}
function Orders() {
  const [orders, setOrders] = useState<Order[] | null>(null),
    [error, setError] = useState("");
  const [expanded, setExpanded] = useState("");
  useEffect(() => {
    api<Order[]>("orders")
      .then(setOrders)
      .catch((e) => setError(e.message));
  }, []);
  const stages = [
      "new",
      "preparing",
      "printing",
      "finishing",
      "ready",
      "out_for_shipment",
      "delivered",
    ],
    labels: Record<string, string> = {
      new: "Confirmed",
      preparing: "Preparing",
      printing: "Printing",
      finishing: "Finishing",
      ready: "Ready",
      out_for_shipment: "Out for shipment",
      delivered: "Completed",
      cancelled: "Cancelled",
    };
  return (
    <div className="page-content">
      <div className="section-heading">
        <div>
          <h1>Ideas in the making.</h1>
          <p>Follow your prints, from first layer to your door.</p>
        </div>
        <Link href="/print" className="button primary">
          <Plus size={18} />
          Start a print
        </Link>
      </div>
      {error && <Notice>{error}</Notice>}
      {orders === null && !error ? (
        <div className="loading-panel">
          <span className="spinner" />
          Loading your orders…
        </div>
      ) : orders?.length ? (
        orders.map((o) => (
          <section className="order-row" key={o.public_id}>
            <button
              onClick={() =>
                setExpanded(expanded === o.public_id ? "" : o.public_id)
              }
              className="order-heading"
            >
              <Package size={25} />
              <span>
                <strong>{o.public_id}</strong>
                <small>
                  {new Date(o.created * 1000).toLocaleDateString("en-GB")}
                </small>
              </span>
              <span className="status-label">
                {labels[o.status] || o.status}
              </span>
              <ChevronRight size={19} />
            </button>
            {expanded === o.public_id && (
              <div className="order-detail">
                <ol className="timeline">
                  {stages.map((s, i) => (
                    <li
                      className={i <= stages.indexOf(o.status) ? "done" : ""}
                      key={s}
                    >
                      <span>
                        {i <= stages.indexOf(o.status) ? (
                          <Check size={13} />
                        ) : null}
                      </span>
                      {labels[s]}
                    </li>
                  ))}
                </ol>
                {!["delivered", "cancelled"].includes(o.status) && (
                  <button
                    className="text-link"
                    onClick={async () => {
                      try {
                        const r = await api<{ message: string }>(
                          `orders/${o.public_id}/cancel`,
                          "POST",
                          {},
                        );
                        setError(r.message);
                      } catch (e) {
                        setError((e as Error).message);
                      }
                    }}
                  >
                    Request cancellation
                  </button>
                )}
              </div>
            )}
          </section>
        ))
      ) : (
        !error && (
          <div className="empty-state">
            <div className="empty-illustration">
              <Package size={48} strokeWidth={1.2} />
            </div>
            <h2>Your first print is waiting.</h2>
            <p>Once you place an order, you can follow its progress here.</p>
            <Link className="button primary" href="/print">
              <Upload size={19} />
              Upload your first model
            </Link>
          </div>
        )
      )}
    </div>
  );
}
function AccountPage({
  account,
  logout,
}: {
  account: Account;
  logout: () => void;
}) {
  const [addresses, setAddresses] = useState<Address[]>([]),
    [deleting, setDeleting] = useState(false),
    [error, setError] = useState("");
  useEffect(() => {
    api<Address[]>("addresses")
      .then(setAddresses)
      .catch(() => {});
  }, []);
  return (
    <div className="page-content account-page">
      <div className="section-heading">
        <div>
          <h1>A space for your ideas.</h1>
          <p>Your account and saved delivery details.</p>
        </div>
      </div>
      {error && <Notice>{error}</Notice>}
      <section className="account-section">
        <h2>Your details</h2>
        <dl>
          <div>
            <dt>Name</dt>
            <dd>{account.name}</dd>
          </div>
          <div>
            <dt>Email</dt>
            <dd>{account.email}</dd>
          </div>
          <div>
            <dt>Sign-in method</dt>
            <dd>
              {account.method === "google" ? "Google" : "Email and password"}
            </dd>
          </div>
        </dl>
        <button className="button secondary" onClick={logout}>
          <LogOut size={17} />
          Sign out
        </button>
      </section>
      <section className="account-section">
        <h2>Saved addresses</h2>
        {addresses.length ? (
          addresses.map((a) => (
            <div className="saved-address" key={a.id}>
              <div>
                <strong>{a.data.fullName}</strong>
                <p>
                  {a.data.building} {a.data.street}, {a.data.city},{" "}
                  {a.data.governorate}
                </p>
                <span className="muted small">{a.data.phone}</span>
              </div>
              <button
                className="icon-button"
                aria-label="Delete address"
                onClick={async () => {
                  await api("addresses/" + a.id, "DELETE");
                  setAddresses((v) => v.filter((x) => x.id !== a.id));
                }}
              >
                <Trash2 size={18} />
              </button>
            </div>
          ))
        ) : (
          <p className="muted">
            Addresses you save at checkout will appear here.
          </p>
        )}
      </section>
      <section className="account-section danger-section">
        <h2>Delete your account</h2>
        <p className="muted">
          This removes your account, saved files, drafts and website order
          history. Ongoing orders must be completed or cancelled first.
        </p>
        {!deleting ? (
          <button className="button danger" onClick={() => setDeleting(true)}>
            Delete account
          </button>
        ) : (
          <div className="delete-confirm">
            <p>
              <strong>Are you sure? This can’t be undone.</strong>
            </p>
            <div className="button-row">
              <button
                className="button danger"
                onClick={async () => {
                  try {
                    await api("account/delete", "POST", {});
                    logout();
                  } catch (e) {
                    setError((e as Error).message);
                    setDeleting(false);
                  }
                }}
              >
                Yes, delete my account
              </button>
              <button
                className="button secondary"
                onClick={() => setDeleting(false)}
              >
                Keep my account
              </button>
            </div>
          </div>
        )}
      </section>
    </div>
  );
}
function ShopContent() {
  const path = usePathname(),
    router = useRouter();
  const [account, setAccount] = useState<Account | null>(null),
    [checked, setChecked] = useState(false),
    [cap, setCap] = useState<Capabilities | null>(null),
    [menu, setMenu] = useState(false),
    [drafts, setDrafts] = useState<
      { id: string; count: number; created: number }[]
    >([]);
  const check = useCallback(() => {
    api<Account>("session")
      .then((a) => {
        setAccount(a);
        if (
          ["/login", "/register", "/forgot-password"].includes(
            window.location.pathname,
          )
        )
          router.replace("/");
      })
      .catch(() => setAccount(null))
      .finally(() => setChecked(true));
  }, [router]);
  useEffect(() => {
    check();
    api<Capabilities>("capabilities")
      .then(setCap)
      .catch(() => {});
  }, [check]);
  useEffect(() => {
    setMenu(false);
    if (account)
      api<typeof drafts>("drafts")
        .then(setDrafts)
        .catch(() => {});
  }, [path, account]);
  const logout = async () => {
    await api("session", "DELETE").catch(() => {});
    setAccount(null);
    router.replace("/login");
  };
  if (!checked)
    return (
      <div className="initial-loading">
        <Brand />
        <span className="spinner" />
        <p>Making room for your ideas…</p>
      </div>
    );
  if (!account || ["/verify", "/reset-password"].includes(path))
    return <Auth onLogin={check} cap={cap} />;
  return (
    <div className="site-shell">
      <header className="site-header">
        <Brand />
        <nav className={menu ? "open" : ""} aria-label="Main navigation">
          {[
            ["/", "Home"],
            ["/print", "Start a print"],
            ["/orders", "My orders"],
            ["/help", "Help"],
          ].map(([href, label]) => (
            <Link
              href={href}
              key={href}
              className={path === href ? "active" : ""}
              aria-current={path === href ? "page" : undefined}
            >
              {label}
            </Link>
          ))}
        </nav>
        <Link
          href="/account"
          className={`profile-button ${path === "/account" ? "active" : ""}`}
          aria-label="Your account"
        >
          <User size={20} />
        </Link>
        <button
          className="menu-button icon-button"
          aria-label={menu ? "Close menu" : "Open menu"}
          onClick={() => setMenu(!menu)}
          aria-expanded={menu}
        >
          {menu ? <X /> : <Menu />}
        </button>
      </header>
      <main>
        {path === "/" ? (
          <Home cap={cap} drafts={drafts} />
        ) : path === "/print" ? (
          <PrintFlow cap={cap} />
        ) : path === "/orders" ? (
          <Orders />
        ) : path === "/account" ? (
          <AccountPage account={account} logout={logout} />
        ) : path === "/help" ? (
          <div className="page-content help-page">
            <div className="help-icon">
              <MessageCircle size={35} />
            </div>
            <h1>Let’s make it happen.</h1>
            <p>
              Need a model designed? More than five copies?
              <br />A print that needs a little extra thought?
            </p>
            <p className="muted">
              Tell us what you have in mind. We’ll help with the next step.
            </p>
            <Support cap={cap} />
            <Link href="/print" className="text-link">
              <ChevronLeft size={17} />
              Back to your print
            </Link>
          </div>
        ) : (
          <div className="empty-state">
            <h1>This page wandered off.</h1>
            <Link href="/" className="button primary">
              Back home
            </Link>
          </div>
        )}
      </main>
      <div className="site-footnote">
        <span>Made for your next idea.</span>
        <span>Print Studio · Egypt</span>
      </div>
    </div>
  );
}
export default function Shop() {
  return (
    <Suspense
      fallback={<div className="initial-loading">Loading your workspace…</div>}
    >
      <ShopContent />
    </Suspense>
  );
}
