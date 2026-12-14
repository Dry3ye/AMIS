import { useState } from "react";
import { Link } from "react-router-dom";
import { requestJson } from "../api";

type Hit = {
  id: string; name: string; kind: string; repo: string; path: string;
  terms: string; commit_hash: string; sha256: string;
};
type Source = Hit & {
  evidence: {field:string; value:string; match:string; used:boolean}[];
  lines: string[];
};
export type Blend = {
  sources: Source[]; hypothesis: string; digest: string;
  rule: Record<string, unknown>; supported: boolean;
};
const headers = {"X-AMIS-Research":"1"};

export function Evidence({draft}:{draft:Blend}) {
  return <div className="atlas-evidence">
    {draft.sources.map(s => <div key={s.id}>
      <strong>{s.name}</strong> · {s.terms}
      <p>{s.path} · {s.commit_hash?.slice(0,12)}</p>
      {s.evidence.map(e => <div key={e.field+e.value}>
        “{e.match}” → {e.field} = {e.value} {!e.used && "(skipped)"}
      </div>)}
      {!s.evidence.length && <p>No supported concept detected.</p>}
      {s.lines.length>0 && <details><summary>Source excerpts</summary><pre>{s.lines.join("\n")}</pre></details>}
    </div>)}
    {draft.supported && <><strong>{draft.hypothesis}</strong>
      <pre>{JSON.stringify(draft.rule,null,2)}</pre></>}
  </div>;
}

export function Atlas({draft,change}:{draft:Blend|null; change:(d:Blend|null)=>void}) {
  const [query,setQuery]=useState("liquidity sweep");
  const [kind,setKind]=useState("Strategy");
  const [hits,setHits]=useState<Hit[]|null>(null);
  const [offset,setOffset]=useState(0);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const [review,setReview]=useState<Blend|null>(null);
  const ids=review?.sources.map(s=>s.id)??[];
  async function run(next:number|string[]) {
    setBusy(true); setError("");
    try {
      if(typeof next==="number"){
        const params=new URLSearchParams({q:query,kind,offset:String(next)});
        setHits(await requestJson<Hit[]>("/discovery/atlas/search?"+params,{headers}));
        setOffset(next);
      } else {
        change(null);
        const params=new URLSearchParams();
        next.forEach(id=>params.append("ids",id));
        setReview(next.length?await requestJson<Blend>("/discovery/atlas/blend?"+params,{headers}):null);
      }
    } catch(e){setError(String(e));} finally {setBusy(false);}
  }
  return <details className="panel research-chat discovery-panel atlas">
    <summary>Atlas · Find and combine local strategies {draft && "· seed applied"}</summary>
    <p>Search the local Atlas index. Choose up to three sources in priority order.</p>
    <fieldset disabled={busy}>
      <form className="studio-grid" onSubmit={e=>{e.preventDefault(); void run(0)}}>
        <input aria-label="Atlas search" required maxLength={120} value={query} onChange={e=>{setQuery(e.target.value);setHits(null)}}/>
        <select aria-label="Atlas category" value={kind} onChange={e=>{setKind(e.target.value);setHits(null)}}>
          <option value="">All files</option>
          {["Strategy","Indicator","Library","Algorithm example","Port","Snippet","Source","Document","Test","Licence"].map(k=><option key={k}>{k}</option>)}
        </select>
        <button className="button">Search Atlas</button>
      </form>
      {error && <p role="alert">{error}</p>}
      {hits && <><div className="atlas-list">
        {!hits.length && "No matching records."}
        {hits.slice(0,20).map(h=><button className="button" key={h.id} title={h.path}
          disabled={ids.includes(h.id)||ids.length>=3} onClick={()=>void run([...ids,h.id])}>
          + {h.name} · {h.repo} · {h.kind}
        </button>)}
      </div>
      {offset>0 && <button className="button" onClick={()=>void run(offset-20)}>Previous</button>}
      {hits.length>20 && <button className="button" onClick={()=>void run(offset+20)}>Next</button>}</>}
      {review && <>
        <p>Keyword-based hypothesis. First match per field wins. Unmatched settings use Studio defaults. Check the rules before testing. Source behaviour may differ.</p>
        {review.sources.map(s=><button key={s.id} className="button" onClick={()=>void run(ids.filter(id=>id!==s.id))}>Remove {s.name}</button>)}
        <Evidence draft={review}/>
        <Link className="inline-link" to="/studio" state={{atlasText: review.sources.map(s=>[s.id,s.path,...s.lines].join("\n")).join("\n\n")}}>Review excerpts in Studio for AI drafting ↗</Link>
        <p>Check source terms before sending excerpts to a cloud provider.</p>
        {review.supported && <button className="button button-primary" onClick={()=>change(draft?null:review)}>{draft?"Detach Atlas seed":"Use reviewed Atlas seed"}</button>}
      </>}
    </fieldset>
  </details>;
}
