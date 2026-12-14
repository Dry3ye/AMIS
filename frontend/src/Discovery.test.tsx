import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import App from "./App";
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
it("starts a discovery job with the selected data and displays failed screens", async () => {
  window.history.pushState({}, "", "/discovery");
  let plan: Record<string, unknown> | null = null;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init: RequestInit) => {
      let data: unknown = [];
      if (url.endsWith("/datasets"))
        data = [
          {
            dataset_id: "gold",
            symbol: "XAUUSD",
            rows: 70000,
            timeframe: "5m",
          },
        ];
      if (url.endsWith("/discovery")) {
        if (init.method === "POST") {
          plan = JSON.parse(String(init.body));
          data = { id: "c1" };
        } else if (plan)
          data = [{ id: "c1", status: "completed", name: "Gold" }];
      }
      if (url.endsWith("/discovery/c1"))
        data = {
          job_id: "c1",
          status: "completed",
          processed: 4,
          total: 6,
          progress: 1,
          result: { outcome: "No candidate qualified" },
          inputs: {
            context: { instrument: "XAUUSD" },
            plan,
            cut: "2025-09-01",
            train_bars: 49000,
            later_bars: 21000,
          },
          rows: [
            {
              rule_id: "k1",
              rule: { trigger: "momentum", lookback: 6, threshold: 1 },
              stage: "train",
              trades: 10,
              index: 1,
              run_id: "run.a",
              reason: "insufficient",
            },
          ],
        };
      return { ok: true, json: async () => data };
    }),
  );
  render(<App />);
  await screen.findByRole("option", { name: "XAUUSD · gold" });
  fireEvent.change(screen.getByLabelText("Dataset"), {
    target: { value: "gold" },
  });
  fireEvent.click(screen.getByLabelText(/Explore context filters/));
  fireEvent.click(screen.getByRole("button", { name: "Start discovery" }));
  expect(await screen.findByText("Small sample")).toBeTruthy();
  expect(plan).toMatchObject({
    coverage: 0.8,
    explore_context: true,
    dataset_id: "gold",
    seed_rule: null,
  });
  expect(screen.getByText(/No candidate qualified/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Use as seed" }));
  expect(
    (screen.getByLabelText("Starting rule") as HTMLSelectElement).value,
  ).toBe("k1");
});

it("requires a reviewed Atlas seed and passes independent cost settings",async()=>{
  window.history.pushState({}, "", "/discovery");
  const hit={id:"a",name:"Sweep",kind:"Strategy",repo:"demo",path:"demo/a",terms:"MIT",lines:[],evidence:[]};
  let submitted:unknown;
  vi.stubGlobal("fetch",vi.fn(async (url:string,init:RequestInit)=>{
    let data:unknown=[];
    if(url.endsWith("/datasets")) data=["XAUUSD","US100"].map(symbol=>({dataset_id:symbol,symbol,rows:500,timeframe:"5m"}));
    if(url.includes("/atlas/search")) data=[hit];
    if(url.includes("/atlas/blend")) data={sources:[hit],digest:"hash",rule:{trigger:"rejection"},supported:true,hypothesis:"Test sweep"};
    if(init.method==="POST"){
      submitted=JSON.parse(String(init.body));
      data={id:""};
    }
    return {ok:true,json:async()=>data};
  }));
  render(<App/>);
  fireEvent.click(await screen.findByText(/Atlas · Find/));
  fireEvent.click(screen.getByText("Search Atlas"));
  fireEvent.click(await screen.findByText(/\+ Sweep/));
  fireEvent.click(await screen.findByText("Use reviewed Atlas seed"));
  fireEvent.change(screen.getByLabelText("Dataset"),{target:{value:"XAUUSD"}});
  fireEvent.click(screen.getByText(/Additional markets/));
  fireEvent.click(screen.getByRole("checkbox",{name:/US100/}));
  fireEvent.change(screen.getByLabelText("US100 spread price"),{target:{value:"1.4"}});
  fireEvent.click(screen.getByText("Start discovery"));
  expect(submitted).toMatchObject({atlas_ids:["a"],atlas_digest:"hash",markets:[{dataset_id:"US100",spread_price:1.4}]});
});

it("launches a local AI experiment with FX costs and requires consent for an adviser",async()=>{
  window.history.pushState({},"","/discovery");
  const post=vi.fn();
  vi.stubGlobal("fetch",vi.fn(async(url:string,init:RequestInit)=>{
    if(url.endsWith("/capabilities"))return Response.json({missing:[],providers:["offline","openai"]});
    if(url.endsWith("/datasets"))return Response.json([{symbol:"GBPUSD",dataset_id:"fx",timeframe:"5m",rows:10000}]);
    if(init.method==="POST"){post(JSON.parse(String(init.body)));return Response.json({id:"test"})}
    if(url.endsWith("/test"))return Response.json({job_id:"test",status:"completed",inputs:{context:{},plan:post.mock.calls[0][0]},rows:[]});
    return Response.json([]);
  }));
  render(<App/>);
  await screen.findByText("GBPUSD · fx");
  fireEvent.change(screen.getByLabelText("Dataset"),{target:{value:"fx"}});
  fireEvent.click(screen.getByLabelText("Autonomous AI research"));
  const adviser=screen.getByLabelText("Strategy adviser");
  fireEvent.change(adviser,{target:{value:"openai"}});
  fireEvent.click(screen.getByRole("button",{name:"Start discovery"}));
  expect(post).not.toHaveBeenCalled();
  fireEvent.change(adviser,{target:{value:"offline"}});
  fireEvent.click(screen.getByRole("button",{name:"Start discovery"}));
  expect(post).toHaveBeenCalledWith(expect.objectContaining({ai:true,risk_usd:12.5,provider:"offline",spread_price:0.00012,cloud_consent:false}));
  await screen.findByText(/AI research · offline/);
});
