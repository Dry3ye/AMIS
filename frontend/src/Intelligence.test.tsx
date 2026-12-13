import {afterEach,expect,it,vi} from "vitest";
import {cleanup,fireEvent,render,screen} from "@testing-library/react";
import App from "./App";

afterEach(()=>{cleanup();vi.unstubAllGlobals();localStorage.clear();});
it("runs the offline comparison and links the evidence to Session Lab",async()=>{
  window.history.pushState({}, "", "/intelligence");
  let submitted=false;
  vi.stubGlobal("fetch",vi.fn(async (url:string,init:RequestInit)=>{
    let data:unknown=[];
    if(url.endsWith("/providers")) data=["offline","openai"];
    if(init.method==="POST"){
      expect(JSON.parse(String(init.body)).provider).toBe("offline");
      submitted=true;
      data={id:1};
    }else if(submitted && url.includes("/threads/")){
      data=[{id:1,status:"complete",prompt:"compare",reply:"Study complete",evidence:[
        {model:"opening_break",run_id:"run.123",target_r:"1.5",is_fixture:true,trade_count:4,
        expectancy_usd:-0.1,expectancy_r:0.2,net_pnl:-0.4,max_closed_drawdown:1,coverage:0.3,profit_factor:0.5}
      ]}];
    }
    return {ok:true,json:async()=>data};
  }));
  render(<App/>);
  await screen.findByRole("option",{name:"openai"});
  fireEvent.click(screen.getByRole("button",{name:"Run comparison"}));
  const link=await screen.findByRole("link",{name:"opening break"});
  expect(link.getAttribute("href")).toBe("/session-lab?run=run.123");
  expect(screen.getByText("-0.100")).toBeTruthy();
  expect(screen.getByText("0.200")).toBeTruthy();
});
