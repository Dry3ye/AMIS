import { useEffect, useRef, useState } from "react";
import { requestJson, API_BASE } from "../api";
import type { Rule } from "./Studio";
import "./IdeaBuilder.css";

type Options = { links: boolean; audio: boolean; providers: string[] };
type Draft = {
  name: string;
  interpretation: string;
  evidence: string[];
  assumptions: string[];
  questions: string[];
  unsupported: string[];
  rule: Rule | null;
};
const headers = { "X-AMIS-Research": "1" };
const jsonHeaders = { ...headers, "Content-Type": "application/json" };
const example =
  "On 5-minute Gold during London and New York, buy after the low breaks the previous 12-bar low by more than 0.25 ATR and closes back inside that range. Reverse for shorts. Use only the first signal after the opening bar, no location filter. Enter on the next open, stop 1.5 ATR from the signal close, target 2R from the fill.";
function photo(source: CanvasImageSource, w: number, h: number) {
  if (!w || !h)
    throw Error("Wait until the video is ready or use a screenshot.");
  const scale = Math.min(1120 / Math.max(w, h), 1);
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(w * scale);
  canvas.height = Math.round(h * scale);
  const ctx = canvas.getContext("2d");
  if (!ctx) throw Error("Cannot read image");
  ctx.drawImage(source, 0, 0, canvas.width, canvas.height);
  const raw = canvas.toDataURL("image/jpeg", 0.77).split(",")[1];
  if (!raw || raw.length > 650000)
    throw Error("Crop this chart to a smaller area.");
  return raw;
}
export function IdeaBuilder({
  incoming,
  apply,
  locked,
}: {
  incoming?: string;
  apply: (rule: Rule, name: string) => void;
  locked: boolean;
}) {
  const [options, setOptions] = useState<Options | null>(null);
  const [provider, setProvider] = useState("");
  const [url, setUrl] = useState("");
  const [clip, setClip] = useState<{
    blob: Blob;
    src: string;
    ext: string;
  } | null>(null);
  const [frames, setFrames] = useState<string[]>([]);
  const [text, setText] = useState<string>(typeof incoming === "string" ? incoming : "");
  const [consent, setConsent] = useState(false);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [draft, setDraft] = useState<Draft | null>(null);
  const [confirmed, setConfirmed] = useState(false);
  const [loaded, setLoaded] = useState(false);
  const [answer, setAnswer] = useState("");
  const player = useRef<HTMLVideoElement>(null);
  const cloud = provider === "openai";
  useEffect(
    () => () => {
      if (clip) URL.revokeObjectURL(clip.src);
    },
    [clip],
  );
  useEffect(() => {
    const ctl = new AbortController();
    requestJson<Options>("/ideas/options", { headers, signal: ctl.signal })
      .then((o) => {
        if (!ctl.signal.aborted) {
          setOptions(o);
          setProvider(
            o.providers.includes("ollama") ? "ollama" : o.providers[0] || "",
          );
        }
      })
      .catch(() => {
        if (!ctl.signal.aborted)
          setError(
            "Cannot reach the AI draft service. Restart the API after upgrading.",
          );
      });
    return () => ctl.abort();
  }, []);
  function invalidate() {
    setDraft(null);
    setConfirmed(false);
    setLoaded(false);
    setAnswer("");
    setError("");
  }
  function clear() {
    invalidate();
    setText("");
    setUrl("");
    setFrames([]);
    setClip(null);
    setConsent(false);
  }
  function addText(value: string) {
    invalidate();
    setText((old) => (old ? old + "\n\n" + value : value));
  }
  function media(blob: Blob, ext: string) {
    if (!["mp4", "webm", "mp3", "wav", "m4a"].includes(ext))
      throw Error("Select MP4, WebM, MP3, M4A or WAV.");
    invalidate();
    setClip({ blob, src: URL.createObjectURL(blob), ext });
    setConsent(false);
  }
  async function perform(label: string, action: () => Promise<void>) {
    if (busy || locked) return;
    setBusy(label);
    setError("");
    try {
      await action();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy("");
    }
  }
  async function fetchLink() {
    const res = await fetch(API_BASE + "/ideas/source", {
      method: "POST",
      headers: jsonHeaders,
      body: JSON.stringify({ url }),
    });
    if (!res.ok)
      throw Error(
        (await res.json()).detail ||
          "Cannot load that post. Try your own clip or captions.",
      );
    if (res.headers.get("content-type")?.startsWith("text/"))
      addText(await res.text());
    else media(await res.blob(), "mp4");
  }
  async function file(f: File) {
    const ext = f.name.split(".").pop()?.toLowerCase() || "";
    if (["txt", "srt", "vtt"].includes(ext)) {
      if (f.size > 200000) throw Error("Use a shorter transcript excerpt.");
      addText(await f.text());
    } else if (f.type.startsWith("image/")) {
      if (frames.length >= 6 || f.size > 12000000)
        throw Error("Use up to six screenshots under 12 MB each.");
      const img = await createImageBitmap(f);
      try {
        const raw = photo(img, img.width, img.height);
        invalidate();
        setFrames([...frames, raw]);
      } finally {
        img.close();
      }
    } else media(f, ext);
  }
  async function transcribe() {
    if (!clip || !consent) return;
    const r = await requestJson<{ text: string }>(
      "/ideas/transcribe?ext=" + clip.ext,
      {
        method: "POST",
        headers: { ...headers, "X-Cloud-Consent": "1" },
        body: clip.blob,
      },
    );
    addText(r.text);
  }
  const context = draft
    ? [draft.interpretation, ...draft.questions, ...draft.unsupported].join(
        "\n",
      )
    : "";
  const notes =
    text +
    (answer.trim()
      ? "\n\nPrevious AI interpretation and questions (unverified):\n" +
        context +
        "\nUser clarification: " +
        answer
      : "");
  async function ask() {
    const result = await requestJson<Draft>("/ideas/draft", {
      method: "POST",
      headers: jsonHeaders,
      body: JSON.stringify({
        provider,
        notes,
        frames,
        cloud_consent: cloud && consent,
      }),
    });
    setText(notes);
    setAnswer("");
    setDraft(result);
    setConfirmed(false);
    setLoaded(false);
  }
  const tooLong = notes.length > 40000;
  return (
    <section className="panel research-chat idea-builder">
      <div className="eyebrow">AI STRATEGY BUILDER</div>
      <h2>Turn a trading video or idea into rules</h2>
      <p className="study-caption">
        Use a public link, add a clip or screenshot you can share, or describe
        the setup. Only the notes and selected frames go into the draft.
      </p>
      <fieldset disabled={locked || !!busy}>
        <div className="idea-source">
          <label className="form-label">
            YouTube or Instagram URL
            <input
              type="url"
              placeholder="Paste a video, Short or Reel link"
              value={url}
              onChange={(e) => setUrl(e.target.value)}
            />
          </label>
          <button
            className="button"
            disabled={!url.trim() || !options?.links}
            onClick={() => void perform("Reading source…", fetchLink)}
          >
            Read link
          </button>
          <label className="button">
            Add file
            <input
              className="idea-file"
              aria-label="Add video, captions or screenshot"
              type="file"
              accept=".mp4,.webm,.mp3,.m4a,.wav,.txt,.srt,.vtt,image/jpeg,image/png,image/webp"
              onChange={(e) => {
                const f = e.target.files?.[0];
                e.target.value = "";
                if (f) void perform("Reading file…", () => file(f));
              }}
            />
          </label>
        </div>
        <p className="study-caption">
          {options && !options.links
            ? "Run make video-tools and refresh to enable public links. "
            : ""}
          YouTube captions first. Public clip fallback up to 10 minutes and 24
          MB. No account login. Files and captions are added to the current
          idea.
        </p>
        {clip && (
          <div className="idea-clip">
            <video controls preload="metadata" src={clip.src} ref={player} />
            <div>
              <p>
                Pause on the chart, then select a frame. Add captions or
                transcribe the audio to include spoken rules.
              </p>
              <button
                className="button"
                disabled={frames.length >= 6}
                onClick={() =>
                  void perform("Adding frame…", async () => {
                    const v = player.current!;
                    const raw = photo(v, v.videoWidth, v.videoHeight);
                    invalidate();
                    setFrames([...frames, raw]);
                  })
                }
              >
                Add current frame
              </button>
              <button
                className="button"
                onClick={() => {
                  setClip(null);
                  setConsent(false);
                }}
              >
                Remove clip
              </button>
              <p>
                {clip.blob.size > 24000000
                  ? "For transcription trim the clip to 24 MB."
                  : !options?.audio
                    ? "Set OPENAI_API_KEY for optional audio transcription."
                    : "Transcription sends the entire clip to OpenAI."}
              </p>
              <button
                className="button"
                disabled={
                  !options?.audio || !consent || clip.blob.size > 24000000
                }
                onClick={() => void perform("Transcribing…", transcribe)}
              >
                Transcribe with OpenAI
              </button>
            </div>
          </div>
        )}
        {frames.length > 0 && (
          <div className="idea-frames">
            {frames.map((frame, i) => (
              <button
                key={i}
                onClick={() => {
                  invalidate();
                  setFrames(frames.filter((_, j) => i !== j));
                }}
              >
                <img
                  src={"data:image/jpeg;base64," + frame}
                  alt={"Chart " + (i + 1)}
                />
                Remove frame {i + 1}
              </button>
            ))}
          </div>
        )}
        <label className="form-label">
          Notes and transcript
          <textarea
            value={text}
            placeholder="What triggers entry? Where do you place the stop and target?"
            onChange={(e) => {
              invalidate();
              setText(e.target.value);
            }}
          />
        </label>
        <div className="studio-actions">
          <button
            className="button button-compact"
            onClick={() => addText(example)}
          >
            Add example
          </button>
          <button className="button button-compact" onClick={clear}>
            Clear source
          </button>
        </div>
        {options && !options.providers.length ? (
          <p role="status">
            AI needs a model. Set ATOS_OLLAMA_MODEL for your local model, or
            ATOS_OPENAI_MODEL and OPENAI_API_KEY for OpenAI. Restart the
            backend. You can still build rules below.
          </p>
        ) : (
          <label className="form-label">
            Draft provider
            <select
              value={provider}
              onChange={(e) => {
                invalidate();
                setProvider(e.target.value);
                setConsent(false);
              }}
            >
              {options?.providers.map((p) => (
                <option key={p} value={p}>
                  {p === "ollama" ? "Ollama · local" : "OpenAI · cloud"}
                </option>
              ))}
            </select>
          </label>
        )}
        {(cloud || clip) && (
          <label className="idea-consent">
            <input
              type="checkbox"
              checked={consent}
              onChange={(e) => setConsent(e.target.checked)}
            />{" "}
            I agree to send the selected material to OpenAI when I request cloud
            drafting or transcription. API charges may apply.
          </label>
        )}
        {tooLong && (
          <p role="alert">
            Trim the source to 40,000 characters including clarifications.
          </p>
        )}
        <div className="studio-actions">
          <button
            className="button button-primary"
            disabled={
              tooLong ||
              (!text.trim() && !frames.length) ||
              !provider ||
              (cloud && !consent)
            }
            onClick={() => void perform("Drafting rules…", ask)}
          >
            {draft ? "Revise draft" : "Draft strategy"}
          </button>
        </div>
        {draft && (
          <div className="idea-review">
            <h2>{draft.name}</h2>
            <p>{draft.interpretation}</p>
            {(
              ["evidence", "assumptions", "questions", "unsupported"] as const
            ).map(
              (k) =>
                draft[k].length > 0 && (
                  <div key={k}>
                    <strong>
                      {k === "unsupported" ? "Unsupported conditions" : k}
                    </strong>
                    <ul>
                      {draft[k].map((line, i) => (
                        <li key={i}>{line}</li>
                      ))}
                    </ul>
                  </div>
                ),
            )}
            <label className="form-label">
              Answers and corrections
              <textarea
                value={answer}
                placeholder="Answer the questions or refine the setup, then revise the draft."
                onChange={(e) => {
                  setAnswer(e.target.value);
                  setConfirmed(false);
                  setLoaded(false);
                }}
              />
            </label>
            <button
              className="button"
              disabled={!answer.trim() || tooLong || (cloud && !consent)}
              onClick={() => void perform("Revising…", ask)}
            >
              Apply answers and revise
            </button>
            {draft.rule ? (
              <>
                <dl className="idea-rule">
                  {Object.entries(draft.rule).map(([k, v]) => (
                    <div key={k}>
                      <dt>{k.replace(/_/g, " ")}</dt>
                      <dd>{v}</dd>
                    </div>
                  ))}
                </dl>
                <label className="idea-consent">
                  <input
                    type="checkbox"
                    disabled={!!answer.trim()}
                    checked={confirmed}
                    onChange={(e) => setConfirmed(e.target.checked)}
                  />{" "}
                  I reviewed the rules and assumptions.
                </label>
                <button
                  className="button button-primary"
                  disabled={!confirmed || !!answer.trim() || loaded}
                  onClick={() => {
                    if (draft.rule) {
                      apply(draft.rule, draft.name);
                      setLoaded(true);
                    }
                  }}
                >
                  {loaded ? "Loaded into builder below" : "Use reviewed rules"}
                </button>
              </>
            ) : (
              <p>
                Draft only. Resolve missing or unsupported rules before testing.
                The controls below are unchanged.
              </p>
            )}
          </div>
        )}
      </fieldset>
      {busy && <p role="status">{busy}</p>}
      {error && <p role="alert">{error}</p>}
    </section>
  );
}
